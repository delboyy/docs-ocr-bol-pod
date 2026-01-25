import base64
import json
import logging
import os
from typing import Any, Dict, List

from google.oauth2.service_account import Credentials
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError

logger = logging.getLogger(__name__)

SCOPES = ["https://www.googleapis.com/auth/documents"]


class GoogleDocsExportError(RuntimeError):
    pass


def _load_service_account_info() -> Dict[str, Any]:
    """Load Google service account credentials from environment variables."""
    raw_json = os.environ.get("GOOGLE_SERVICE_ACCOUNT_JSON")
    raw_b64 = os.environ.get("GOOGLE_SERVICE_ACCOUNT_B64")

    if raw_json:
        try:
            info = json.loads(raw_json)
        except json.JSONDecodeError as exc:
            raise GoogleDocsExportError(f"Invalid GOOGLE_SERVICE_ACCOUNT_JSON: {exc}") from exc
    elif raw_b64:
        try:
            decoded = base64.b64decode(raw_b64).decode("utf-8")
            info = json.loads(decoded)
        except Exception as exc:
            raise GoogleDocsExportError(f"Invalid GOOGLE_SERVICE_ACCOUNT_B64: {exc}") from exc
    else:
        raise GoogleDocsExportError(
            "Missing Google service account credentials. Set GOOGLE_SERVICE_ACCOUNT_JSON or GOOGLE_SERVICE_ACCOUNT_B64."
        )

    email = info.get("client_email", "")
    return info, email


def _get_document_service():
    """Get authenticated Google Docs service."""
    info, _ = _load_service_account_info()
    creds = Credentials.from_service_account_info(info, scopes=SCOPES)
    service = build("docs", "v1", credentials=creds, cache_discovery=False)
    return service


def _get_drive_service():
    """Get authenticated Google Drive service for document creation."""
    info, _ = _load_service_account_info()
    creds = Credentials.from_service_account_info(info, scopes=["https://www.googleapis.com/auth/drive"])
    service = build("drive", "v3", credentials=creds, cache_discovery=False)
    return service


def _replace_placeholders(text: str, payload: Dict[str, Any]) -> str:
    """Replace placeholders in template text with values from payload."""
    if not text or not isinstance(text, str):
        return text

    # Replace {{key}} style placeholders
    result = text
    for key, value in payload.items():
        if value is None:
            continue
        placeholder = f"{{{{{key}}}}}"
        result = result.replace(placeholder, str(value))

    return result


def _create_document_from_template(
    drive_service,
    docs_service,
    template_id: str,
    folder_id: str | None,
    document_name: str,
) -> str:
    """Create a new Google Doc from a template."""
    # Copy the template file
    file_metadata = {"name": document_name}
    if folder_id:
        file_metadata["parents"] = [folder_id]

    try:
        copied_file = drive_service.files().copy(
            fileId=template_id,
            body=file_metadata,
        ).execute()
        new_doc_id = copied_file.get("id")
        return new_doc_id
    except HttpError as exc:
        if "file not found" in str(exc).lower():
            raise GoogleDocsExportError(f"Template document not found: {template_id}") from exc
        raise GoogleDocsExportError(f"Failed to copy template: {exc}") from exc


def _update_document_text(docs_service, doc_id: str, payload: Dict[str, Any]) -> Dict[str, Any]:
    """Update document text with payload values using batch update."""
    # Get current document to find text elements
    doc = docs_service.documents().get(documentId=doc_id).execute()
    content = doc.get("body", {}).get("content", [])

    requests = []
    replacements = []

    # Find all text elements and collect placeholders
    for element in content:
        if "paragraph" in element:
            paragraph = element["paragraph"]
            for text_element in paragraph.get("elements", []):
                if "textRun" in text_element:
                    text_content = text_element["textRun"].get("content", "")

                    # Find all {{placeholder}} patterns
                    import re
                    placeholders = re.findall(r'\{\{(\w+)\}\}', text_content)
                    for placeholder in placeholders:
                        if placeholder in payload and payload[placeholder] is not None:
                            replacements.append({
                                "placeholder": placeholder,
                                "value": str(payload[placeholder])
                            })

    # Build replacement requests
    for replacement in replacements:
        requests.append({
            "replaceAllText": {
                "containsText": {
                    "text": f"{{{{{replacement['placeholder']}}}}}",
                    "matchCase": True
                },
                "replaceText": replacement["value"]
            }
        })

    if not requests:
        return {"updated": False, "message": "No placeholders found to replace"}

    try:
        docs_service.documents().batchUpdate(
            documentId=doc_id,
            body={"requests": requests}
        ).execute()
        return {"updated": True, "replacements": len(requests)}
    except HttpError as exc:
        raise GoogleDocsExportError(f"Failed to update document: {exc}") from exc


def _create_document_from_scratch(
    docs_service,
    document_name: str,
    payload: Dict[str, Any],
    config: Dict[str, Any],
) -> str:
    """Create a new document from scratch with formatted content."""
    # Build document structure
    title = config.get("title") or f"Export {payload.get('doc_id', 'Document')}"
    sections = config.get("sections", [])

    if not sections:
        # Default simple format
        body = {
            "title": document_name,
            "content": [
                {
                    "paragraph": {
                        "elements": [
                            {
                                "textRun": {
                                    "content": f"Export generated at {payload.get('timestamp', '')}\n\n"
                                }
                            }
                        ]
                    }
                }
            ]
        }
    else:
        body = {"title": document_name, "content": []}
        for section in sections:
            section_type = section.get("type", "paragraph")
            field = section.get("field")
            content_text = section.get("content", "")

            if field and field in payload:
                content_text = str(payload[field])

            if section_type == "heading":
                body["content"].append({
                    "paragraph": {
                        "elements": [{
                            "textRun": {
                                "content": content_text + "\n",
                                "textStyle": {
                                    "bold": True,
                                    "fontSize": {"magnitude": 18, "unit": "PT"}
                                }
                            }
                        }]
                    }
                })
            else:
                body["content"].append({
                    "paragraph": {
                        "elements": [{
                            "textRun": {"content": content_text + "\n"}
                        }]
                    }
                })

    try:
        doc = docs_service.documents().create(body=body).execute()
        return doc.get("documentId")
    except HttpError as exc:
        raise GoogleDocsExportError(f"Failed to create document: {exc}") from exc


def export_to_docs(
    payload: Dict[str, Any],
    config: Dict[str, Any],
) -> Dict[str, Any]:
    """
    Export data to Google Docs.

    Args:
        payload: The extracted data to export
        config: Export configuration containing:
            - template_id: Optional Google Docs template ID
            - folder_id: Optional Google Drive folder ID for new documents
            - document_name: Name for the document (supports placeholders)
            - sections: Configuration for from-scratch document creation
            - share_with: Optional list of email addresses to share with

    Returns:
        Dict with document_id, URL, and metadata
    """
    doc_id = None
    try:
        docs_service = _get_document_service()
        drive_service = _get_drive_service()

        template_id = config.get("template_id")
        folder_id = config.get("folder_id")
        document_name = config.get("document_name") or "Export Document"
        share_with = config.get("share_with", [])

        # Replace placeholders in document name
        document_name = _replace_placeholders(document_name, payload)

        if template_id:
            # Create from template
            logger.info(f"Creating document from template: {template_id}")
            doc_id = _create_document_from_template(
                drive_service,
                docs_service,
                template_id,
                folder_id,
                document_name,
            )
            # Update with payload
            result = _update_document_text(docs_service, doc_id, payload)
            logger.info(f"Template document updated: {result}")
        else:
            # Create from scratch
            logger.info("Creating document from scratch")
            doc_id = _create_document_from_scratch(
                docs_service,
                document_name,
                payload,
                config,
            )

        # Share document if requested
        share_results = []
        if share_with and isinstance(share_with, list):
            for email in share_with:
                try:
                    drive_service.permissions().create(
                        fileId=doc_id,
                        body={
                            "type": "user",
                            "role": "writer",
                            "emailAddress": email
                        },
                        sendNotificationEmail=False
                    ).execute()
                    share_results.append(email)
                except HttpError as exc:
                    logger.warning(f"Failed to share with {email}: {exc}")

        # Get document URL
        doc_url = f"https://docs.google.com/document/d/{doc_id}/edit"

        return {
            "document_id": doc_id,
            "document_url": doc_url,
            "document_name": document_name,
            "shared_with": share_results,
            "method": "template" if template_id else "scratch"
        }

    except GoogleDocsExportError:
        raise
    except HttpError as exc:
        message = str(exc)
        if "not found" in message.lower():
            raise GoogleDocsExportError(f"Google Docs resource not found. {message}") from exc
        if "permission" in message.lower():
            raise GoogleDocsExportError(
                f"Google Docs permission error. Ensure service account has access. {message}"
            ) from exc
        raise GoogleDocsExportError(f"Google Docs export failed: {message}") from exc
    except Exception as exc:
        raise GoogleDocsExportError(f"Google Docs export failed: {exc}") from exc
