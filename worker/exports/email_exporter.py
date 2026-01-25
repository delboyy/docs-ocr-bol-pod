import base64
import csv
import io
import json
import logging
import os
from datetime import datetime, timezone
from email.mime.base import MIMEBase
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from typing import Any, Dict, List, Optional

import boto3
from botocore.exceptions import ClientError

logger = logging.getLogger(__name__)


class EmailExportError(RuntimeError):
    pass


def _flatten_dict(data: Dict[str, Any], prefix: str = "", separator: str = "_") -> Dict[str, Any]:
    """Flatten nested dictionaries into a single-level dictionary."""
    items = {}
    for key, value in data.items():
        new_key = f"{prefix}{separator}{key}" if prefix else key
        if isinstance(value, dict):
            items.update(_flatten_dict(value, new_key, separator))
        elif isinstance(value, list):
            # Convert lists to JSON strings or comma-separated values
            if all(isinstance(v, (str, int, float)) for v in value):
                items[new_key] = ", ".join(str(v) for v in value)
            else:
                items[new_key] = json.dumps(value)
        else:
            items[new_key] = value
    return items


def _generate_csv(payload: Dict[str, Any], config: Dict[str, Any]) -> bytes:
    """Generate CSV file from payload data."""
    delimiter = config.get("csv_delimiter", ",")
    include_headers = config.get("csv_include_headers", True)
    flatten_nested = config.get("csv_flatten_nested", True)
    fields = config.get("fields")

    # Flatten data if configured
    if flatten_nested:
        data = _flatten_dict(payload)
    else:
        data = payload

    # Use specified fields or all fields
    if fields and isinstance(fields, list):
        headers = fields
        rows = [[data.get(field, "") for field in headers]]
    else:
        headers = list(data.keys())
        rows = [[headers]]

    # Add data row
    if fields and isinstance(fields, list):
        row_data = [data.get(field, "") for field in fields]
        rows.append(row_data)
    else:
        row_data = [data.get(header, "") for header in headers]
        rows.append(row_data)

    # Convert nested structures to JSON strings for CSV
    for i, row in enumerate(rows):
        for j, value in enumerate(row):
            if isinstance(value, (dict, list)):
                rows[i][j] = json.dumps(value)

    output = io.StringIO()
    writer = csv.writer(output, delimiter=delimiter)

    if include_headers:
        writer.writerow(headers)
    writer.writerow(row_data)

    output.seek(0)
    return output.getvalue().encode("utf-8")


def _generate_pdf(payload: Dict[str, Any], config: Dict[str, Any]) -> Optional[bytes]:
    """
    Generate PDF file from payload data.
    Note: This is a simple text-based PDF. For complex PDFs, use a library like reportlab or weasyprint.
    """
    try:
        from reportlab.lib.pagesizes import letter
        from reportlab.lib.styles import getSampleStyleSheet
        from reportlab.lib.units import inch
        from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle
        from reportlab.lib import colors

        # Create in-memory PDF
        buffer = io.BytesIO()
        doc = SimpleDocTemplate(buffer, pagesize=letter)
        styles = getSampleStyleSheet()
        story = []

        # Add title
        title = config.get("pdf_title", "Export Data")
        story.append(Paragraph(title, styles["Title"]))
        story.append(Spacer(1, 0.2 * inch))

        # Add timestamp
        timestamp = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
        story.append(Paragraph(f"<b>Generated:</b> {timestamp}", styles["Normal"]))
        story.append(Spacer(1, 0.2 * inch))

        # Add data as table
        data_dict = _flatten_dict(payload)
        table_data = [["Field", "Value"]]

        for key, value in sorted(data_dict.items()):
            if value is None:
                value = ""
            elif isinstance(value, (dict, list)):
                value = json.dumps(value, indent=2)
            table_data.append([key, str(value)])

        table = Table(table_data, colWidths=[2.5 * inch, 4 * inch])
        table.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (-1, 0), colors.grey),
            ('TEXTCOLOR', (0, 0), (-1, 0), colors.whitesmoke),
            ('ALIGN', (0, 0), (-1, -1), 'LEFT'),
            ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
            ('FONTSIZE', (0, 0), (-1, 0), 12),
            ('BOTTOMPADDING', (0, 0), (-1, 0), 12),
            ('BACKGROUND', (0, 1), (-1, -1), colors.beige),
            ('GRID', (0, 0), (-1, -1), 1, colors.black),
        ]))

        story.append(table)
        doc.build(story)

        pdf_bytes = buffer.getvalue()
        buffer.close()
        return pdf_bytes

    except ImportError:
        logger.warning("reportlab not installed, PDF generation skipped")
        return None
    except Exception as exc:
        logger.warning(f"Failed to generate PDF: {exc}")
        return None


def _get_ses_client():
    """Get AWS SES client."""
    region = os.environ.get("AWS_SES_REGION", "us-east-1")
    return boto3.client("ses", region_name=region)


def _render_template(template: str, payload: Dict[str, Any]) -> str:
    """Replace placeholders in email template with payload values."""
    if not template or not isinstance(template, str):
        return template

    result = template
    for key, value in payload.items():
        if value is None:
            continue
        placeholder = f"{{{{{key}}}}}"
        result = result.replace(placeholder, str(value))

    # Replace common metadata
    result = result.replace("{{timestamp}}", datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC"))
    result = result.replace("{{date}}", datetime.now(timezone.utc).strftime("%Y-%m-%d"))

    return result


def send_email(
    payload: Dict[str, Any],
    config: Dict[str, Any],
) -> Dict[str, Any]:
    """
    Send email with extracted data and attachments.

    Args:
        payload: The extracted data to export
        config: Email configuration containing:
            - to: Recipient email addresses (list or string)
            - subject: Email subject line (supports placeholders)
            - body: Email body (supports placeholders)
            - from: Optional sender email (default: verified SES identity)
            - attachments: List of attachments to include ('csv', 'pdf', 'json')
            - csv_delimiter: CSV delimiter (default: ',')
            - pdf_title: Title for PDF attachment

    Returns:
        Dict with message_id and metadata
    """
    to_addresses = config.get("to")
    if not to_addresses:
        raise EmailExportError("Missing recipient email address (to)")

    # Convert single email to list
    if isinstance(to_addresses, str):
        to_addresses = [to_addresses]

    subject = config.get("subject") or "Export Data"
    body = config.get("body") or "Please find the attached export data."
    from_email = config.get("from") or os.environ.get("AWS_SES_FROM_EMAIL", "noreply@example.com")
    attachments = config.get("attachments", [])

    # Render subject and body with payload
    subject = _render_template(subject, payload)
    body = _render_template(body, payload)

    # Create multipart message
    msg = MIMEMultipart()
    msg["From"] = from_email
    msg["To"] = ", ".join(to_addresses)
    msg["Subject"] = subject

    # Add body
    msg.attach(MIMEText(body, "plain"))

    # Add attachments
    attachment_metadata = []

    if "csv" in attachments:
        csv_filename = config.get("csv_filename", f"export_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv")
        csv_data = _generate_csv(payload, config)

        part = MIMEBase("application", "octet-stream")
        part.set_payload(csv_data)
        part.add_header(
            "Content-Disposition",
            f"attachment; filename= {csv_filename}",
        )
        msg.attach(part)
        attachment_metadata.append({"type": "csv", "filename": csv_filename, "size": len(csv_data)})

    if "pdf" in attachments:
        pdf_filename = config.get("pdf_filename", f"export_{datetime.now().strftime('%Y%m%d_%H%M%S')}.pdf")
        pdf_data = _generate_pdf(payload, config)

        if pdf_data:
            part = MIMEBase("application", "octet-stream")
            part.set_payload(pdf_data)
            part.add_header(
                "Content-Disposition",
                f"attachment; filename= {pdf_filename}",
            )
            msg.attach(part)
            attachment_metadata.append({"type": "pdf", "filename": pdf_filename, "size": len(pdf_data)})

    if "json" in attachments:
        json_filename = config.get("json_filename", f"export_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json")
        json_data = json.dumps(payload, indent=2, ensure_ascii=True).encode("utf-8")

        part = MIMEBase("application", "octet-stream")
        part.set_payload(json_data)
        part.add_header(
            "Content-Disposition",
            f"attachment; filename= {json_filename}",
        )
        msg.attach(part)
        attachment_metadata.append({"type": "json", "filename": json_filename, "size": len(json_data)})

    # Send email via AWS SES
    try:
        ses_client = _get_ses_client()

        # Convert message to raw
        raw_message = {
            "Source": from_email,
            "Destinations": to_addresses,
            "RawMessage": {
                "Data": msg.as_string()
            }
        }

        response = ses_client.send_raw_email(**raw_message)
        message_id = response.get("MessageId")

        logger.info(f"Email sent successfully: {message_id} to {', '.join(to_addresses)}")

        return {
            "message_id": message_id,
            "to_addresses": to_addresses,
            "from_address": from_email,
            "subject": subject,
            "attachments": attachment_metadata,
            "status": "sent"
        }

    except ClientError as exc:
        error_code = exc.response.get("Error", {}).get("Code")
        error_msg = exc.response.get("Error", {}).get("Message")

        if error_code == "MessageRejected":
            raise EmailExportError(f"Email rejected: {error_msg}") from exc
        elif error_code == "AccessDenied":
            raise EmailExportError(f"AWS SES access denied. Check credentials: {error_msg}") from exc
        elif error_code == "InvalidParameterValue":
            raise EmailExportError(f"Invalid parameter: {error_msg}") from exc
        else:
            raise EmailExportError(f"AWS SES error: {error_msg}") from exc
    except Exception as exc:
        raise EmailExportError(f"Failed to send email: {exc}") from exc
