import base64
import json
import logging
import os
import re
from datetime import date as Date, datetime
from typing import Any, Dict, List, Tuple

from google.oauth2.service_account import Credentials
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError

from worker.exports.mapping import apply_mapping

logger = logging.getLogger(__name__)

SCOPES = ["https://www.googleapis.com/auth/spreadsheets"]
BASE_FIELDS = [
    "doc_id",
    "source",
    "doc_type",
    "vendor_name",
    "invoice_number",
    "date",
    "subtotal",
    "vat_amount",
    "total",
    "currency",
]


class GoogleSheetsExportError(RuntimeError):
    pass


def _load_service_account_info() -> Tuple[dict, str]:
    raw_json = os.environ.get("GOOGLE_SERVICE_ACCOUNT_JSON")
    raw_b64 = os.environ.get("GOOGLE_SERVICE_ACCOUNT_B64")
    if raw_json:
        try:
            info = json.loads(raw_json)
        except json.JSONDecodeError as exc:
            raise GoogleSheetsExportError(f"Invalid GOOGLE_SERVICE_ACCOUNT_JSON: {exc}") from exc
    elif raw_b64:
        try:
            decoded = base64.b64decode(raw_b64).decode("utf-8")
            info = json.loads(decoded)
        except Exception as exc:
            raise GoogleSheetsExportError(f"Invalid GOOGLE_SERVICE_ACCOUNT_B64: {exc}") from exc
    else:
        raise GoogleSheetsExportError(
            "Missing Google service account credentials. Set GOOGLE_SERVICE_ACCOUNT_JSON or GOOGLE_SERVICE_ACCOUNT_B64."
        )
    email = info.get("client_email", "")
    return info, email


def preflight_google_sheets(config: Dict[str, Any]) -> str:
    spreadsheet_id = config.get("spreadsheet_id")
    if not spreadsheet_id:
        raise GoogleSheetsExportError("Destination config missing spreadsheet_id")
    _, email = _load_service_account_info()
    if not email:
        raise GoogleSheetsExportError(
            "Google service account credentials missing client_email. Recreate the JSON key and try again."
        )
    return email


def _get_sheet_titles(service, spreadsheet_id: str) -> List[str]:
    resp = service.spreadsheets().get(
        spreadsheetId=spreadsheet_id,
        fields="sheets(properties(title))",
    ).execute()
    sheets = resp.get("sheets", [])
    return [s.get("properties", {}).get("title") for s in sheets if s.get("properties")]


def _get_sheet_meta(service, spreadsheet_id: str) -> Dict[str, Dict[str, Any]]:
    resp = service.spreadsheets().get(
        spreadsheetId=spreadsheet_id,
        fields="sheets(properties(sheetId,title,gridProperties(frozenRowCount)))",
    ).execute()
    sheets = resp.get("sheets", [])
    meta: Dict[str, Dict[str, Any]] = {}
    for sheet in sheets:
        props = sheet.get("properties") or {}
        title = props.get("title")
        if not title:
            continue
        meta[title] = {
            "sheetId": props.get("sheetId"),
            "frozenRowCount": (props.get("gridProperties") or {}).get("frozenRowCount", 0),
        }
    return meta


def _normalize_header(value: str) -> str:
    cleaned = re.sub(r"\s+", " ", value or "").strip().lower()
    cleaned = cleaned.replace(" ", "_")
    cleaned = re.sub(r"[^a-z0-9_]", "", cleaned)
    cleaned = re.sub(r"_+", "_", cleaned)
    return cleaned


def _serialize_value(value: Any) -> Any:
    if isinstance(value, (datetime, Date)):
        return value.isoformat()
    return value


def _ensure_sheet(service, spreadsheet_id: str, sheet_name: str, create_if_missing: bool) -> None:
    titles = _get_sheet_titles(service, spreadsheet_id)
    if sheet_name in titles:
        return
    if not create_if_missing:
        raise GoogleSheetsExportError(
            f"Sheet '{sheet_name}' not found. Create it first or enable create_sheet_if_missing."
        )
    service.spreadsheets().batchUpdate(
        spreadsheetId=spreadsheet_id,
        body={
            "requests": [{"addSheet": {"properties": {"title": sheet_name}}}],
        },
    ).execute()


def _resolve_canonical_headers(
    config: Dict[str, Any],
    columns: Any,
    include_extras: bool,
    extras_column: str,
) -> List[str]:
    headers = config.get("headers")
    if isinstance(headers, list) and headers:
        canonical = [str(h) for h in headers]
    elif isinstance(columns, list):
        canonical = [str(col) for col in columns]
    elif isinstance(columns, dict):
        canonical = list(columns.keys())
    else:
        canonical = list(BASE_FIELDS)

    if include_extras and extras_column:
        normalized = {_normalize_header(h) for h in canonical}
        if _normalize_header(extras_column) not in normalized:
            canonical.append(extras_column)
    return canonical


def ensure_sheet_schema(
    service,
    spreadsheet_id: str,
    sheet_name: str,
    config: Dict[str, Any],
    columns: Any,
) -> Tuple[List[str], int]:
    schema_mode = (config.get("schema_mode") or "add_missing").lower()
    include_extras = bool(config.get("include_extras", True))
    extras_column = config.get("extras_column") or "extras_json"
    freeze_header = bool(config.get("freeze_header", True))
    create_header_if_missing = bool(config.get("create_header_if_missing", False))
    aliases = config.get("aliases") or {}
    rename_allowed = bool(config.get("rename_allowed", False))

    canonical_headers = _resolve_canonical_headers(config, columns, include_extras, extras_column)

    header_resp = service.spreadsheets().values().get(
        spreadsheetId=spreadsheet_id,
        range=f"{sheet_name}!1:1",
    ).execute()
    header_values = header_resp.get("values", [])
    headers = header_values[0] if header_values else []

    added_headers = 0
    if not headers or not any(h for h in headers):
        if not create_header_if_missing:
            return headers, 0
        headers = list(canonical_headers)
        service.spreadsheets().values().update(
            spreadsheetId=spreadsheet_id,
            range=f"{sheet_name}!1:1",
            valueInputOption="RAW",
            body={"values": [headers]},
        ).execute()
        added_headers = len(headers)
    else:
        if schema_mode == "rename" and not rename_allowed:
            schema_mode = "add_missing"

        if schema_mode == "rename" and aliases:
            alias_map = {_normalize_header(k): v for k, v in aliases.items() if v}
            normalized_headers = [_normalize_header(str(h)) for h in headers]
            new_headers = list(headers)
            renamed = 0
            for idx, header in enumerate(headers):
                normalized = _normalize_header(str(header))
                if normalized in alias_map:
                    target = alias_map[normalized]
                    target_norm = _normalize_header(target)
                    if target_norm and target_norm not in normalized_headers:
                        new_headers[idx] = target
                        renamed += 1
                        normalized_headers[idx] = target_norm
            if renamed:
                service.spreadsheets().values().update(
                    spreadsheetId=spreadsheet_id,
                    range=f"{sheet_name}!1:1",
                    valueInputOption="RAW",
                    body={"values": [new_headers]},
                ).execute()
                headers = new_headers

        if schema_mode == "add_missing":
            if config.get("headers"):
                required = canonical_headers
            else:
                required = ["doc_id", "source"]
                if include_extras and extras_column:
                    required.append(extras_column)

            normalized_headers = {_normalize_header(str(h)) for h in headers if h}
            missing = [
                header
                for header in required
                if _normalize_header(header) and _normalize_header(header) not in normalized_headers
            ]
            if missing:
                headers = list(headers) + list(missing)
                service.spreadsheets().values().update(
                    spreadsheetId=spreadsheet_id,
                    range=f"{sheet_name}!1:1",
                    valueInputOption="RAW",
                    body={"values": [headers]},
                ).execute()
                added_headers = len(missing)

    if freeze_header:
        meta = _get_sheet_meta(service, spreadsheet_id)
        sheet_meta = meta.get(sheet_name)
        if sheet_meta and sheet_meta.get("sheetId") is not None:
            service.spreadsheets().batchUpdate(
                spreadsheetId=spreadsheet_id,
                body={
                    "requests": [
                        {
                            "updateSheetProperties": {
                                "properties": {
                                    "sheetId": sheet_meta["sheetId"],
                                    "gridProperties": {"frozenRowCount": 1},
                                },
                                "fields": "gridProperties.frozenRowCount",
                            }
                        }
                    ]
                },
            ).execute()

    return headers, added_headers


def _extract_row(payload: dict, columns: Any) -> Tuple[List[str], List[Any]]:
    if isinstance(columns, dict):
        column_names = list(columns.keys())
        row_values: List[Any] = []
        for column in column_names:
            spec = columns[column]
            mapped = apply_mapping(payload, {"fields": {column: spec}})
            row_values.append(mapped.get(column))
        return column_names, row_values

    if isinstance(columns, list):
        column_names = [str(col) for col in columns]
        row_values = [payload.get(col) for col in column_names]
        return column_names, row_values

    column_names = list(payload.keys())
    row_values = [payload.get(col) for col in column_names]
    return column_names, row_values


def append_row(payload: Dict[str, Any], config: Dict[str, Any]) -> Dict[str, Any]:
    spreadsheet_id = config.get("spreadsheet_id")
    sheet_name = config.get("sheet_name") or "Sheet1"
    create_header_if_missing = bool(config.get("create_header_if_missing", False))
    create_sheet_if_missing = bool(config.get("create_sheet_if_missing", False))
    columns = config.get("columns")
    aliases = config.get("aliases") or {}
    extras_column = config.get("extras_column") or "extras_json"
    include_extras = bool(config.get("include_extras", True))

    if not spreadsheet_id:
        raise GoogleSheetsExportError("Destination config missing spreadsheet_id")

    info, email = _load_service_account_info()
    creds = Credentials.from_service_account_info(info, scopes=SCOPES)
    service = build("sheets", "v4", credentials=creds, cache_discovery=False)

    try:
        _ensure_sheet(service, spreadsheet_id, sheet_name, create_sheet_if_missing)

        headers, added_headers = ensure_sheet_schema(service, spreadsheet_id, sheet_name, config, columns)
        if (not headers or not any(h for h in headers)) and not create_header_if_missing:
            raise GoogleSheetsExportError(
                "Sheet has no header row. Enable create_header_if_missing or add headers."
            )
        schema_mode = (config.get("schema_mode") or "add_missing").lower()
        logger.info(
            "SHEETS_SCHEMA mode=%s added_headers=%s header_count=%s",
            schema_mode,
            added_headers,
            len(headers),
        )

        values: Dict[str, Any] = {}
        if payload:
            values.update(payload)
        if isinstance(columns, dict):
            mapped_payload = apply_mapping(payload, {"fields": columns})
            values.update(mapped_payload)
        elif isinstance(columns, list):
            for key in columns:
                key_str = str(key)
                values.setdefault(key_str, payload.get(key_str) if payload else None)
        else:
            for key in BASE_FIELDS:
                values.setdefault(key, payload.get(key) if payload else None)

        known_keys = set(BASE_FIELDS)
        if isinstance(columns, list):
            known_keys.update(str(key) for key in columns)
        if isinstance(columns, dict):
            known_keys.update(columns.keys())
        if aliases:
            known_keys.update(aliases.values())

        normalized_known = {_normalize_header(k): k for k in known_keys if k}
        normalized_values = {_normalize_header(k): _serialize_value(v) for k, v in values.items() if v is not None}
        alias_map = {_normalize_header(k): v for k, v in aliases.items() if v}
        extras_key = _normalize_header(extras_column)

        row_values: List[Any] = ["" for _ in headers]
        filled = 0
        used_keys: set[str] = set()
        for idx, header in enumerate(headers):
            normalized = _normalize_header(str(header))
            if not normalized:
                continue
            field_key = None
            if normalized in alias_map:
                field_key = alias_map[normalized]
            elif normalized in normalized_known:
                field_key = normalized_known[normalized]
            if field_key:
                value = values.get(field_key)
                if value is None:
                    alt_key = normalized_known.get(_normalize_header(field_key))
                    if alt_key:
                        value = values.get(alt_key)
                        field_key = alt_key
                if value is not None:
                    row_values[idx] = _serialize_value(value)
                    filled += 1
                    used_keys.add(field_key)
                continue
            if normalized == extras_key and include_extras:
                # Filled later once we know unused keys.
                continue

        extras_payload = {
            k: _serialize_value(v)
            for k, v in values.items()
            if k not in used_keys and v is not None and not str(k).startswith("_")
        }
        extras_keys = len(extras_payload)

        if include_extras and extras_key and extras_key in [_normalize_header(str(h)) for h in headers]:
            extras_json = (
                json.dumps(extras_payload, separators=(",", ":"), ensure_ascii=True) if extras_payload else ""
            )
            for idx, header in enumerate(headers):
                if _normalize_header(str(header)) == extras_key:
                    row_values[idx] = extras_json
                    if extras_json:
                        filled += 1
                    break

        append_resp = service.spreadsheets().values().append(
            spreadsheetId=spreadsheet_id,
            range=f"{sheet_name}!A1",
            valueInputOption="USER_ENTERED",
            insertDataOption="INSERT_ROWS",
            body={"values": [row_values]},
        ).execute()
    except HttpError as exc:
        message = str(exc)
        share_hint = f"Share the sheet with {email} and confirm spreadsheet_id is correct."
        if "The caller does not have permission" in message or "not have permission" in message:
            raise GoogleSheetsExportError(f"Google Sheets permission error. {share_hint}") from exc
        if "Requested entity was not found" in message or "notFound" in message:
            raise GoogleSheetsExportError(f"Google Sheets not found. {share_hint}") from exc
        raise GoogleSheetsExportError(f"Google Sheets export failed: {message}") from exc
    except GoogleSheetsExportError:
        raise
    except Exception as exc:
        raise GoogleSheetsExportError(f"Google Sheets export failed: {exc}") from exc

    updates = append_resp.get("updates", {})
    updated_range = updates.get("updatedRange")
    updated_rows = updates.get("updatedRows")
    return {
        "updatedRange": updated_range,
        "updatedRows": updated_rows,
        "sheet_name": sheet_name,
        "spreadsheet_id": spreadsheet_id,
        "mapped_headers": len(headers),
        "filled": filled,
        "extras_keys": extras_keys,
    }
