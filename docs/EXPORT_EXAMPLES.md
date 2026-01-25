# Export System Examples

This document provides practical examples for using the export system.

## Google Sheets Examples

### Basic Append to Existing Sheet

```python
from worker.exports.google_sheets_exporter import export_to_sheets

payload = {
    "invoice_number": "INV-001",
    "vendor_name": "ACME Corp",
    "total": 100.00,
    "date": "2024-01-15"
}

config = {
    "spreadsheet_id": "1BxiMVs0XRA5nFMdKvBdBZjGMUUqptbfs",
    "sheet_name": "Invoices"
}

result = export_to_sheets(payload, config)
print(f"Updated range: {result['updatedRange']}")
```

### Create Headers and Append

```python
payload = {
    "invoice_number": "INV-001",
    "vendor_name": "ACME Corp",
    "total": 100.00
}

config = {
    "spreadsheet_id": "1BxiMVs0XRA5nFMdKvBdBZjGMUUqptbfs",
    "sheet_name": "NewSheet",
    "headers": ["Invoice #", "Vendor", "Total"],
    "columns": {
        "Invoice #": "invoice_number",
        "Vendor": "vendor_name",
        "Total": "total"
    },
    "create_sheet_if_missing": True,
    "create_header_if_missing": True
}

result = export_to_sheets(payload, config)
```

### Nested Field Mapping

```python
payload = {
    "invoice": {
        "number": "INV-001",
        "total": 100.00
    },
    "vendor": {
        "name": "ACME Corp",
        "email": "contact@acme.com"
    }
}

config = {
    "spreadsheet_id": "1BxiMVs0XRA5nFMdKvBdBZjGMUUqptbfs",
    "columns": {
        "Invoice Number": {"path": "invoice.number"},
        "Invoice Total": {"path": "invoice.total"},
        "Vendor Name": {"path": "vendor.name"},
        "Vendor Email": {"path": "vendor.email"}
    },
    "create_header_if_missing": True
}

result = export_to_sheets(payload, config)
```

## Google Docs Examples

### Create from Template

```python
from worker.exports.google_docs_exporter import export_to_docs

payload = {
    "doc_id": "DOC-001",
    "vendor_name": "ACME Corp",
    "invoice_number": "INV-001",
    "total": "$100.00",
    "date": "2024-01-15"
}

config = {
    "template_id": "1BxiMVs0XRA5nFMdKvBdBZjGMUUqptbfs",
    "document_name": "Invoice {{invoice_number}} - {{vendor_name}}",
    "share_with": ["billing@example.com", "client@example.com"]
}

result = export_to_docs(payload, config)
print(f"Document URL: {result['document_url']}")
```

### Create from Scratch

```python
payload = {
    "title": "Monthly Invoice Report",
    "month": "January 2024",
    "total_invoices": 10,
    "total_amount": 5000.00
}

config = {
    "folder_id": "0Bxxxxxxxxxxxx",
    "document_name": "{{title}} - {{month}}",
    "sections": [
        {
            "type": "heading",
            "content": "{{title}}"
        },
        {
            "type": "paragraph",
            "content": "Report for {{month}}"
        },
        {
            "type": "paragraph",
            "content": "Total Invoices: {{total_invoices}}"
        },
        {
            "type": "paragraph",
            "content": "Total Amount: ${{total_amount}}"
        }
    ]
}

result = export_to_docs(payload, config)
```

## Email Examples

### Simple Email with JSON Attachment

```python
from worker.exports.email_exporter import send_email

payload = {
    "invoice_number": "INV-001",
    "vendor_name": "ACME Corp",
    "total": 100.00
}

config = {
    "to": "billing@example.com",
    "subject": "New Invoice: {{invoice_number}}",
    "body": """
    Hello,

    A new invoice from {{vendor_name}} has been received.

    Total: ${{total}}

    Please find the details attached.

    Best regards,
    Accounting
    """,
    "attachments": ["json"]
}

result = send_email(payload, config)
print(f"Message ID: {result['message_id']}")
```

### Email with Multiple Attachments

```python
config = {
    "to": ["billing@example.com", "manager@example.com"],
    "subject": "Invoice {{invoice_number}} from {{vendor_name}}",
    "body": "Please find the invoice details in multiple formats attached.",
    "from_email": "noreply@yourcompany.com",
    "attachments": ["json", "csv", "pdf"],
    "csv_filename": "invoice_{{invoice_number}}.csv",
    "pdf_filename": "invoice_{{invoice_number}}.pdf",
    "json_filename": "invoice_{{invoice_number}}.json"
}

result = send_email(payload, config)
```

### Email with CSV Customization

```python
config = {
    "to": "data@example.com",
    "subject": "Data Export",
    "attachments": ["csv"],
    "csv_delimiter": ";",  # Use semicolon for European Excel
    "csv_flatten_nested": True,
    "csv_filename": "export_{{timestamp}}.csv"
}

result = send_email(payload, config)
```

## Webhook Examples

### Zapier Integration

```python
from worker.exports.webhook import send_webhook

payload = {
    "invoice_number": "INV-001",
    "vendor_name": "ACME Corp",
    "total": 100.00
}

config = {
    "url": "https://hooks.zapier.com/hooks/catch/123/abc/",
    "headers": {"X-Source": "ExportSystem"},
    "timeout_seconds": 15
}

result = send_webhook(payload, config)
print(f"Status: {result['status_code']}")
```

### Make (Integromat) Integration

```python
config = {
    "url": "https://hook.us1.make.com/your-webhook-id",
    "headers": {
        "Authorization": "Bearer your-api-token",
        "Content-Type": "application/json"
    },
    "timeout_seconds": 30,
    "max_retries": 5
}

result = send_webhook(payload, config)
```

### Custom Webhook with Retry Logic

```python
config = {
    "url": "https://api.yourservice.com/exports",
    "headers": {
        "X-API-Key": "your-api-key",
        "X-Webhook-Secret": "your-secret"
    },
    "timeout_seconds": 20,
    "max_retries": 3,
    "backoff_seconds": 5
}

result = send_webhook(payload, config)
```

## API Examples

### Create Export Destination via API

```bash
curl -X POST http://localhost:8000/api/exports/destinations \
  -H "Content-Type: application/json" \
  -d '{
    "name": "Google Sheets - Invoices",
    "type": "google_sheets",
    "enabled": true,
    "auto_export": true,
    "config": {
      "spreadsheet_id": "1BxiMVs0XRA5nFMdKvBdBZjGMUUqptbfs",
      "sheet_name": "Invoices",
      "create_header_if_missing": true
    }
  }'
```

### Trigger Export via API

```bash
curl -X POST http://localhost:8000/api/exports/trigger \
  -H "Content-Type: application/json" \
  -d '{
    "document_id": "uuid-of-document",
    "force": false
  }'
```

### One-Time Export via API

```bash
curl -X POST "http://localhost:8000/api/exports/one-time?document_id=uuid" \
  -H "Content-Type: application/json" \
  -d '{
    "destination_type": "google_sheets",
    "config": {
      "spreadsheet_id": "1BxiMVs0XRA5nFMdKvBdBZjGMUUqptbfs",
      "sheet_name": "Test"
    }
  }'
```

### List Export Destinations

```bash
curl http://localhost:8000/api/exports/destinations
```

### List Only Google Sheets Destinations

```bash
curl "http://localhost:8000/api/exports/destinations?destination_type=google_sheets&enabled_only=true"
```

### Get Export Run Details

```bash
curl http://localhost:8000/api/exports/export-run-id
```

## Complex Workflows

### Chain Multiple Exports

```python
from worker.exports.google_sheets_exporter import export_to_sheets
from worker.exports.google_docs_exporter import export_to_docs
from worker.exports.email_exporter import send_email

payload = {
    "invoice_number": "INV-001",
    "vendor_name": "ACME Corp",
    "total": 100.00,
    "date": "2024-01-15"
}

# 1. Export to Google Sheets
sheets_result = export_to_sheets(
    payload,
    config={
        "spreadsheet_id": "sheets-id",
        "sheet_name": "Invoices",
        "create_header_if_missing": True
    }
)

# 2. Create Google Doc
docs_result = export_to_docs(
    payload,
    config={
        "template_id": "template-id",
        "document_name": "Invoice {{invoice_number}}"
    }
)

# 3. Send notification email
email_result = send_email(
    payload,
    config={
        "to": ["billing@example.com"],
        "subject": "Invoice processed: {{invoice_number}}",
        "body": f"""
        Invoice has been processed.

        Google Sheets: {sheets_result.get('updatedRange')}
        Google Doc: {docs_result.get('document_url')}
        """,
        "attachments": ["json"]
    }
)

print("All exports completed!")
```

### Conditional Export Based on Amount

```python
def export_invoice(payload):
    total = float(payload.get("total", 0))

    # Large amounts get full treatment
    if total > 1000:
        # Google Sheets + Google Docs + Email
        export_to_sheets(payload, sheets_config)
        export_to_docs(payload, docs_config)
        send_email(payload, {
            "to": ["manager@example.com", "billing@example.com"],
            "subject": "Large Invoice: {{invoice_number}}",
            "attachments": ["json", "csv", "pdf"]
        })
    # Medium amounts get email only
    elif total > 100:
        send_email(payload, {
            "to": ["billing@example.com"],
            "subject": "Invoice: {{invoice_number}}",
            "attachments": ["json"]
        })
    # Small amounts just go to sheets
    else:
        export_to_sheets(payload, sheets_config)

# Usage
export_invoice(payload)
```

### Batch Export with Error Handling

```python
import logging
from worker.exports.google_sheets_exporter import GoogleSheetsExportError

logger = logging.getLogger(__name__)

def batch_export_to_sheets(records, config):
    """Export multiple records with error handling."""
    results = {
        "success": [],
        "failed": []
    }

    for record in records:
        try:
            result = export_to_sheets(record, config)
            results["success"].append({
                "record": record,
                "result": result
            })
            logger.info(f"Exported record {record.get('id')}")
        except GoogleSheetsExportError as e:
            results["failed"].append({
                "record": record,
                "error": str(e)
            })
            logger.error(f"Failed to export record {record.get('id')}: {e}")

    return results

# Usage
records = [
    {"id": 1, "invoice_number": "INV-001", "total": 100},
    {"id": 2, "invoice_number": "INV-002", "total": 200},
    {"id": 3, "invoice_number": "INV-003", "total": 300}
]

config = {
    "spreadsheet_id": "sheet-id",
    "sheet_name": "BatchExport",
    "create_header_if_missing": True
}

results = batch_export_to_sheets(records, config)
print(f"Success: {len(results['success'])}, Failed: {len(results['failed'])}")
```

## Configuration Templates

### Google Sheets - Standard Invoice Tracking

```python
INVOICE_SHEETS_CONFIG = {
    "spreadsheet_id": "your-sheet-id",
    "sheet_name": "Invoices",
    "headers": [
        "Invoice Number",
        "Vendor Name",
        "Date",
        "Subtotal",
        "VAT",
        "Total",
        "Currency",
        "Status"
    ],
    "columns": {
        "Invoice Number": "invoice_number",
        "Vendor Name": "vendor_name",
        "Date": "invoice_date",
        "Subtotal": "subtotal",
        "VAT": "vat_amount",
        "Total": "total",
        "Currency": "currency",
        "Status": "status"
    },
    "create_header_if_missing": True
}
```

### Email - Standard Invoice Notification

```python
INVOICE_EMAIL_CONFIG = {
    "to": ["billing@example.com"],
    "subject": "New Invoice: {{invoice_number}} from {{vendor_name}}",
    "body": """
    Dear Billing Team,

    A new invoice has been received:

    Invoice Number: {{invoice_number}}
    Vendor: {{vendor_name}}
    Date: {{invoice_date}}
    Subtotal: ${{subtotal}}
    VAT: ${{vat_amount}}
    Total: ${{total}}

    Please find the full details attached.

    Best regards,
    Automated Invoice Processing
    """,
    "attachments": ["json", "pdf"],
    "pdf_filename": "invoice_{{invoice_number}}.pdf"
}
```

### Google Docs - Invoice Report Template

```python
INVOICE_DOCS_CONFIG = {
    "template_id": "your-template-id",
    "folder_id": "your-folder-id",
    "document_name": "Invoice Report {{invoice_number}}",
    "share_with": ["billing@example.com", "vendor@example.com"]
}
```

### Webhook - Real-time Notification

```python
WEBHOOK_CONFIG = {
    "url": "https://hooks.zapier.com/hooks/catch/abc/123/",
    "headers": {
        "X-Source": "InvoiceSystem",
        "X-Event-Type": "invoice_received"
    },
    "timeout_seconds": 10,
    "max_retries": 3
}
```

## Testing

### Test All Exporters

```python
from worker.exports.google_sheets_exporter import export_to_sheets
from worker.exports.google_docs_exporter import export_to_docs
from worker.exports.email_exporter import send_email
from worker.exports.webhook import send_webhook

test_payload = {
    "test_id": "TEST-001",
    "timestamp": "2024-01-15T10:00:00Z",
    "value": 100.00
}

print("Testing Google Sheets...")
result = export_to_sheets(test_payload, sheets_test_config)
print(f"✓ Google Sheets: {result}")

print("\nTesting Google Docs...")
result = export_to_docs(test_payload, docs_test_config)
print(f"✓ Google Docs: {result}")

print("\nTesting Email...")
result = send_email(test_payload, email_test_config)
print(f"✓ Email: {result}")

print("\nTesting Webhook...")
result = send_webhook(test_payload, webhook_test_config)
print(f"✓ Webhook: {result}")
```

## Environment Setup

### Google Sheets/Docs

```bash
export GOOGLE_SERVICE_ACCOUNT_JSON='{
  "type": "service_account",
  "project_id": "your-project",
  "private_key_id": "...",
  "private_key": "...",
  "client_email": "export-system@your-project.iam.gserviceaccount.com",
  "client_id": "...",
  "auth_uri": "https://accounts.google.com/o/oauth2/auth",
  "token_uri": "https://oauth2.googleapis.com/token"
}'
```

### Email (AWS SES)

```bash
export AWS_SES_REGION=us-east-1
export AWS_SES_FROM_EMAIL=noreply@yourcompany.com
export AWS_ACCESS_KEY_ID=AKIAXXXXXXXXXXXXXXXX
export AWS_SECRET_ACCESS_KEY=xxxxxxxxxxxxxxxxxxxxxx
```
