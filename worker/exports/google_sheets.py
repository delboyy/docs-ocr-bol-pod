import base64
import json
import logging
import os
from typing import Any, Dict, List, Tuple

from google.oauth2.service_account import Credentials
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError

from worker.exports.mapping import apply_mapping

logger = logging.getLogger(__name__)

SCOPES = ["https://www.googleapis.com/auth/spreadsheets"]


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

    if not spreadsheet_id:
        raise GoogleSheetsExportError("Destination config missing spreadsheet_id")

    info, email = _load_service_account_info()
    creds = Credentials.from_service_account_info(info, scopes=SCOPES)
    service = build("sheets", "v4", credentials=creds, cache_discovery=False)

    try:
        _ensure_sheet(service, spreadsheet_id, sheet_name, create_sheet_if_missing)

        column_names, row_values = _extract_row(payload, columns)
        if create_header_if_missing and column_names:
            header_resp = service.spreadsheets().values().get(
                spreadsheetId=spreadsheet_id,
                range=f"{sheet_name}!1:1",
            ).execute()
            existing = header_resp.get("values", [])
            if not existing or not any(existing[0]):
                service.spreadsheets().values().update(
                    spreadsheetId=spreadsheet_id,
                    range=f"{sheet_name}!1:1",
                    valueInputOption="RAW",
                    body={"values": [column_names]},
                ).execute()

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
    }
