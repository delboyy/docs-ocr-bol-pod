import base64
import json
import logging
import os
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
    """Load Google service account credentials from environment variables."""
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


def preflight(config: Dict[str, Any]) -> str:
    """
    Validate configuration and return service account email.

    Args:
        config: Export configuration

    Returns:
        Service account email

    Raises:
        GoogleSheetsExportError: If configuration is invalid
    """
    spreadsheet_id = config.get("spreadsheet_id")
    if not spreadsheet_id:
        raise GoogleSheetsExportError("Destination config missing spreadsheet_id")

    _, email = _load_service_account_info()
    if not email:
        raise GoogleSheetsExportError(
            "Google service account credentials missing client_email. Recreate the JSON key and try again."
        )

    return email


def _get_sheets_service():
    """Get authenticated Google Sheets service."""
    info, _ = _load_service_account_info()
    creds = Credentials.from_service_account_info(info, scopes=SCOPES)
    service = build("sheets", "v4", credentials=creds, cache_discovery=False)
    return service


def _get_sheet_titles(service, spreadsheet_id: str) -> List[str]:
    """Get list of sheet titles in a spreadsheet."""
    resp = service.spreadsheets().get(
        spreadsheetId=spreadsheet_id,
        fields="sheets(properties(title))",
    ).execute()
    sheets = resp.get("sheets", [])
    return [s.get("properties", {}).get("title") for s in sheets if s.get("properties")]


def _ensure_sheet(service, spreadsheet_id: str, sheet_name: str, create_if_missing: bool) -> None:
    """Ensure a sheet exists, optionally creating it."""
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


def _serialize_value(value: Any) -> Any:
    """Serialize a value for Google Sheets."""
    if isinstance(value, (datetime, Date)):
        return value.isoformat()
    if isinstance(value, (dict, list)):
        return json.dumps(value, ensure_ascii=True)
    return value


def _get_existing_headers(service, spreadsheet_id: str, sheet_name: str) -> List[str]:
    """Get existing headers from sheet."""
    header_resp = service.spreadsheets().values().get(
        spreadsheetId=spreadsheet_id,
        range=f"{sheet_name}!1:1",
    ).execute()
    header_values = header_resp.get("values", [])
    return header_values[0] if header_values else []


def _ensure_headers(
    service,
    spreadsheet_id: str,
    sheet_name: str,
    config: Dict[str, Any],
    payload: Dict[str, Any],
) -> List[str]:
    """Ensure sheet has headers matching configuration."""
    create_header_if_missing = bool(config.get("create_header_if_missing", False))
    headers = config.get("headers")

    # Get existing headers
    existing = _get_existing_headers(service, spreadsheet_id, sheet_name)

    # If no headers exist
    if not existing:
        if not create_header_if_missing:
            raise GoogleSheetsExportError(
                "Sheet has no header row. Enable create_header_if_missing or add headers manually."
            )

        # Determine headers from config or payload
        if isinstance(headers, list) and headers:
            final_headers = list(headers)
        else:
            # Use fields from config or payload
            columns = config.get("columns")
            if isinstance(columns, list):
                final_headers = list(columns)
            elif isinstance(columns, dict):
                final_headers = list(columns.keys())
            else:
                final_headers = list(payload.keys()) if payload else []

        # Write headers
        service.spreadsheets().values().update(
            spreadsheetId=spreadsheet_id,
            range=f"{sheet_name}!1:1",
            valueInputOption="RAW",
            body={"values": [final_headers]},
        ).execute()

        return final_headers

    # Headers exist, return them
    return existing


def _prepare_row_data(
    payload: Dict[str, Any],
    headers: List[str],
    config: Dict[str, Any],
) -> List[Any]:
    """Prepare row data from payload based on headers."""
    columns = config.get("columns")
    row_values = []

    if isinstance(columns, dict):
        # Use column mapping
        for header in headers:
            mapping = columns.get(header)
            if mapping:
                mapped = apply_mapping(payload, {"fields": {header: mapping}})
                value = mapped.get(header)
            else:
                value = payload.get(header)
            row_values.append(_serialize_value(value))
    elif isinstance(columns, list):
        # Use column list as field mapping
        for header in headers:
            value = payload.get(header)
            row_values.append(_serialize_value(value))
    else:
        # Direct field lookup
        for header in headers:
            value = payload.get(header)
            row_values.append(_serialize_value(value))

    return row_values


def export_to_sheets(
    payload: Dict[str, Any],
    config: Dict[str, Any],
) -> Dict[str, Any]:
    """
    Export data to Google Sheets.

    Args:
        payload: The extracted data to export
        config: Export configuration containing:
            - spreadsheet_id: Google Sheets spreadsheet ID
            - sheet_name: Sheet name (default: "Sheet1")
            - headers: List of column headers
            - columns: Column mapping (dict or list)
            - create_sheet_if_missing: Create sheet if it doesn't exist
            - create_header_if_missing: Create header row if missing

    Returns:
        Dict with updatedRange, updatedRows, and metadata
    """
    try:
        # Validate configuration
        preflight(config)

        spreadsheet_id = config.get("spreadsheet_id")
        sheet_name = config.get("sheet_name") or "Sheet1"
        create_sheet_if_missing = bool(config.get("create_sheet_if_missing", False))
        create_header_if_missing = bool(config.get("create_header_if_missing", False))

        # Get service
        service = _get_sheets_service()

        # Ensure sheet exists
        _ensure_sheet(service, spreadsheet_id, sheet_name, create_sheet_if_missing)

        # Ensure headers exist
        headers = _ensure_headers(service, spreadsheet_id, sheet_name, config, payload)

        # Prepare row data
        row_values = _prepare_row_data(payload, headers, config)

        # Append row
        append_resp = service.spreadsheets().values().append(
            spreadsheetId=spreadsheet_id,
            range=f"{sheet_name}!A1",
            valueInputOption="USER_ENTERED",
            insertDataOption="INSERT_ROWS",
            body={"values": [row_values]},
        ).execute()

        updates = append_resp.get("updates", {})
        updated_range = updates.get("updatedRange")
        updated_rows = updates.get("updatedRows")

        logger.info(
            f"Exported to Google Sheets: spreadsheet={spreadsheet_id} "
            f"sheet={sheet_name} range={updated_range}"
        )

        return {
            "updatedRange": updated_range,
            "updatedRows": updated_rows,
            "sheet_name": sheet_name,
            "spreadsheet_id": spreadsheet_id,
            "columns_count": len(headers),
        }

    except HttpError as exc:
        message = str(exc)
        _, email = _load_service_account_info()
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
