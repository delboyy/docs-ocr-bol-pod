# Export System Documentation

## Overview

The export system provides flexible data export capabilities to multiple destinations including Google Sheets, Google Docs, Email, and Webhooks. All exporters support authentication, error handling, logging, and webhook integration for platforms like Zapier and Make.

## Architecture

```
worker/exports/
├── __init__.py              # Main export module exports
├── mapping.py               # Field mapping utilities
├── webhook.py               # Webhook exporter
├── google_sheets.py         # Legacy Google Sheets exporter
├── google_sheets_exporter.py # New Google Sheets exporter
├── google_docs_exporter.py  # Google Docs exporter
└── email_exporter.py        # Email exporter

api/routers/
└── exports.py               # API endpoints for export management
```

## Exporters

### Google Sheets Exporter

**Module:** `worker.exports.google_sheets_exporter`

**Function:** `export_to_sheets(payload, config)`

**Configuration:**
```python
{
    "spreadsheet_id": "your_spreadsheet_id",  # Required
    "sheet_name": "Sheet1",                   # Optional, default "Sheet1"
    "headers": ["col1", "col2", "col3"],      # Optional
    "columns": {                              # Optional column mapping
        "col1": "field1",
        "col2": {"path": "nested.field"}
    },
    "create_sheet_if_missing": False,         # Optional, default False
    "create_header_if_missing": False         # Optional, default False
}
```

**Features:**
- Append to existing sheets
- Auto-create headers
- Column mapping support
- Nested field support
- Webhook integration via Zapier/Make

**Environment Variables:**
```
GOOGLE_SERVICE_ACCOUNT_JSON='{"type":"service_account",...}'
# or
GOOGLE_SERVICE_ACCOUNT_B64='base64_encoded_json'
```

**Example:**
```python
from worker.exports.google_sheets_exporter import export_to_sheets

result = export_to_sheets(
    payload={"invoice_number": "INV-001", "total": 100.00},
    config={
        "spreadsheet_id": "1BxiMVs0XRA5nFMdKvBdBZjGMUUqptbfs",
        "sheet_name": "Invoices",
        "headers": ["Invoice Number", "Total"],
        "columns": {
            "Invoice Number": "invoice_number",
            "Total": "total"
        },
        "create_header_if_missing": True
    }
)
```

### Google Docs Exporter

**Module:** `worker.exports.google_docs_exporter`

**Function:** `export_to_docs(payload, config)`

**Configuration (Template Mode):**
```python
{
    "template_id": "your_template_doc_id",     # Optional
    "folder_id": "your_drive_folder_id",       # Optional
    "document_name": "Export {{doc_id}}",       # Supports placeholders
    "share_with": ["email@example.com"],       # Optional
}
```

**Configuration (From Scratch):**
```python
{
    "folder_id": "your_drive_folder_id",
    "document_name": "Export {{doc_id}}",
    "share_with": ["email@example.com"],
    "sections": [
        {
            "type": "heading",
            "field": "vendor_name",
            "content": "Vendor: {{vendor_name}}"
        },
        {
            "type": "paragraph",
            "field": "description",
            "content": "{{description}}"
        }
    ]
}
```

**Features:**
- Create from template with placeholder replacement
- Create from scratch with custom sections
- Share documents with specific users
- Support for formatted content

**Example:**
```python
from worker.exports.google_docs_exporter import export_to_docs

result = export_to_docs(
    payload={"doc_id": "123", "vendor_name": "ACME Corp", "total": 100.00},
    config={
        "template_id": "1BxiMVs0XRA5nFMdKvBdBZjGMUUqptbfs",
        "document_name": "Invoice {{doc_id}}",
        "share_with": ["billing@example.com"]
    }
)
```

### Email Exporter

**Module:** `worker.exports.email_exporter`

**Function:** `send_email(payload, config)`

**Configuration:**
```python
{
    "to": "recipient@example.com",  # Required, or list of emails
    "subject": "Export Data",       # Supports placeholders
    "body": "Please find attached...",  # Supports placeholders
    "from_email": "sender@example.com",  # Optional
    "attachments": ["json", "csv", "pdf"],  # Attachment types
    "csv_filename": "export.csv",       # Optional
    "pdf_filename": "export.pdf",       # Optional
    "json_filename": "export.json",     # Optional
    "csv_delimiter": ",",               # Optional, default ","
    "csv_flatten_nested": True          # Optional, default True
}
```

**Features:**
- CSV export with flattening support
- PDF export with formatted tables
- JSON export
- Multiple recipients
- Template placeholders
- AWS SES integration

**Environment Variables:**
```
AWS_SES_REGION=us-east-1
AWS_SES_FROM_EMAIL=noreply@example.com
AWS_ACCESS_KEY_ID=your_access_key
AWS_SECRET_ACCESS_KEY=your_secret_key
```

**Example:**
```python
from worker.exports.email_exporter import send_email

result = send_email(
    payload={"invoice_number": "INV-001", "total": 100.00},
    config={
        "to": ["billing@example.com", "accounting@example.com"],
        "subject": "New Invoice: {{invoice_number}}",
        "body": "Please find the invoice details attached.",
        "attachments": ["json", "csv", "pdf"]
    }
)
```

### Webhook Exporter

**Module:** `worker.exports.webhook`

**Function:** `send_webhook(payload, config)`

**Configuration:**
```python
{
    "url": "https://your-webhook-url.com/endpoint",  # Required
    "headers": {"X-Custom-Header": "value"},         # Optional
    "timeout_seconds": 10,                           # Optional, default 10
    "max_retries": 3,                                # Optional, default 3
    "backoff_seconds": 2                             # Optional, default 2
}
```

**Features:**
- Retry logic with exponential backoff
- Custom headers
- Timeout configuration
- Perfect for Zapier/Make integration

**Example:**
```python
from worker.exports.webhook import send_webhook

result = send_webhook(
    payload={"invoice_number": "INV-001", "total": 100.00},
    config={
        "url": "https://hooks.zapier.com/hooks/catch/123/abc/",
        "headers": {"X-API-Key": "your-api-key"},
        "timeout_seconds": 15
    }
)
```

## API Endpoints

### Trigger Export

**Endpoint:** `POST /api/exports/trigger`

**Request:**
```json
{
    "document_id": "uuid-of-document",
    "destination_id": "uuid-of-destination",  // Optional
    "force": false
}
```

**Response:**
```json
{
    "status": "triggered",
    "document_id": "uuid",
    "export_runs": [
        {
            "run_id": "uuid",
            "destination_id": "uuid",
            "destination_type": "google_sheets"
        }
    ]
}
```

### One-Time Export

**Endpoint:** `POST /api/exports/one-time?document_id=uuid`

**Request:**
```json
{
    "destination_type": "google_sheets",
    "config": {
        "spreadsheet_id": "your-sheet-id",
        "sheet_name": "Data"
    }
}
```

**Response:**
```json
{
    "status": "success",
    "type": "google_sheets",
    "result": {
        "updatedRange": "Sheet1!A2:D2",
        "updatedRows": 1,
        "spreadsheet_id": "your-sheet-id"
    }
}
```

### List Destinations

**Endpoint:** `GET /api/exports/destinations`

**Query Parameters:**
- `destination_type`: Filter by type (webhook, google_sheets, google_docs, email)
- `enabled_only`: Return only enabled destinations (true/false)

**Response:**
```json
[
    {
        "id": "uuid",
        "name": "My Google Sheet",
        "type": "google_sheets",
        "enabled": true,
        "auto_export": false,
        "config": {...},
        "template_id": "uuid",
        "created_at": "2024-01-01T00:00:00Z"
    }
]
```

### Create Destination

**Endpoint:** `POST /api/exports/destinations`

**Request:**
```json
{
    "name": "My Export Destination",
    "type": "google_sheets",
    "enabled": true,
    "auto_export": false,
    "config": {
        "spreadsheet_id": "your-sheet-id"
    },
    "template_id": "uuid"
}
```

### Update Destination

**Endpoint:** `PATCH /api/exports/destinations/{destination_id}`

**Request:**
```json
{
    "name": "Updated Name",
    "enabled": false,
    "config": {...}
}
```

### Delete Destination

**Endpoint:** `DELETE /api/exports/destinations/{destination_id}`

### Get Export Run

**Endpoint:** `GET /api/exports/{export_run_id}`

**Response:**
```json
{
    "id": "uuid",
    "document_id": "uuid",
    "destination_id": "uuid",
    "status": "success",
    "attempts": 1,
    "last_error": null,
    "result_json": {...},
    "created_at": "2024-01-01T00:00:00Z"
}
```

### List Destination Runs

**Endpoint:** `GET /api/exports/destinations/{destination_id}/runs`

**Query Parameters:**
- `limit`: Number of results (default 50)
- `offset`: Pagination offset (default 0)
- `status`: Filter by status (success, failed, pending)

## Error Handling

All exporters raise specific error exceptions:

- `GoogleSheetsExportError`: Google Sheets export failures
- `GoogleDocsExportError`: Google Docs export failures
- `EmailExportError`: Email export failures
- `WebhookExportError`: Webhook export failures

Errors include descriptive messages and are logged appropriately.

## Webhook Integration (Zapier/Make)

### Zapier

1. Create a Zap with "Webhooks by Zapier" as trigger
2. Select "Catch Hook"
3. Copy the webhook URL
4. Use it in your `webhook` exporter configuration

Example Zapier webhook config:
```python
config = {
    "url": "https://hooks.zapier.com/hooks/catch/123/abc/",
    "timeout_seconds": 15
}
```

### Make (Integromat)

1. Create a new scenario
2. Add "Webhooks" module
3. Select "Custom webhook"
4. Copy the webhook URL
5. Use it in your `webhook` exporter configuration

Example Make webhook config:
```python
config = {
    "url": "https://hook.us1.make.com/your-webhook-id",
    "headers": {"X-Auth-Token": "your-token"},
    "timeout_seconds": 15
}
```

## Dependencies

### Worker
```
google-api-python-client==2.147.0
google-auth==2.34.0
google-auth-httplib2==0.2.0
reportlab==4.0.7  # For PDF generation
```

### API
```
google-api-python-client==2.147.0
google-auth==2.34.0
google-auth-httplib2==0.2.0
reportlab==4.0.7
```

## Setup Instructions

### 1. Google Service Account

1. Go to Google Cloud Console
2. Create a service account
3. Grant permissions:
   - **Sheets:** Editor on target spreadsheets
   - **Docs:** Editor on target documents
   - **Drive:** View/Edit access to folders
4. Download JSON key file
5. Set environment variable:

```bash
export GOOGLE_SERVICE_ACCOUNT_JSON='$(cat /path/to/key.json)'
# or base64 encoded
export GOOGLE_SERVICE_ACCOUNT_B64='$(base64 /path/to/key.json)'
```

### 2. AWS SES

1. Verify sender email in AWS SES
2. Create IAM user with SES permissions
3. Set environment variables:

```bash
export AWS_SES_REGION=us-east-1
export AWS_SES_FROM_EMAIL=noreply@example.com
export AWS_ACCESS_KEY_ID=your_access_key
export AWS_SECRET_ACCESS_KEY=your_secret_key
```

### 3. Install Dependencies

```bash
pip install -r requirements-worker.txt  # For worker
pip install -r requirements-api.txt      # For API
```

## Common Use Cases

### Export to Google Sheets with Auto Headers

```python
config = {
    "spreadsheet_id": "1BxiMVs0XRA5nFMdKvBdBZjGMUUqptbfs",
    "sheet_name": "Invoices",
    "headers": ["Invoice #", "Vendor", "Amount", "Date"],
    "columns": {
        "Invoice #": "invoice_number",
        "Vendor": "vendor_name",
        "Amount": "total",
        "Date": "invoice_date"
    },
    "create_header_if_missing": True
}
```

### Create Google Doc from Template

```python
config = {
    "template_id": "1BxiMVs0XRA5nFMdKvBdBZjGMUUqptbfs",
    "folder_id": "0Bxxxxxxxxxxxx",
    "document_name": "Invoice {{invoice_number}}",
    "share_with": ["client@example.com"]
}
```

### Email with Multiple Attachments

```python
config = {
    "to": ["recipient1@example.com", "recipient2@example.com"],
    "subject": "Invoice {{invoice_number}} from {{vendor_name}}",
    "body": """
    Dear Team,

    Please find attached the invoice details.

    Best regards,
    Billing Department
    """,
    "attachments": ["json", "csv", "pdf"],
    "csv_filename": "invoice_{{invoice_number}}.csv"
}
```

### Webhook to Zapier

```python
config = {
    "url": "https://hooks.zapier.com/hooks/catch/123/abc/",
    "headers": {"X-API-Key": "your-zapier-key"},
    "timeout_seconds": 15,
    "max_retries": 5
}
```

## Testing

### Test Google Sheets Export

```python
from worker.exports.google_sheets_exporter import export_to_sheets

result = export_to_sheets(
    payload={"test": "data"},
    config={"spreadsheet_id": "your-sheet-id"}
)
print(result)
```

### Test Email Export

```python
from worker.exports.email_exporter import send_email

result = send_email(
    payload={"test": "data"},
    config={
        "to": "your-email@example.com",
        "subject": "Test Export",
        "attachments": ["json"]
    }
)
print(result)
```

## Troubleshooting

### Google Sheets Permission Denied

**Error:** `The caller does not have permission`

**Solution:**
1. Get service account email from JSON key
2. Open Google Sheet
3. Click Share → Add service account email
4. Grant "Editor" permission

### AWS SES Email Rejected

**Error:** `MessageRejected`

**Solution:**
1. Verify sender email in AWS SES console
2. Ensure you're out of SES sandbox (request production access)
3. Check recipient email is verified (if in sandbox)

### PDF Generation Fails

**Error:** PDF not generated

**Solution:**
1. Install reportlab: `pip install reportlab`
2. Check payload contains valid data
3. Try with simple payload first

## Best Practices

1. **Always validate configuration** before calling exporters
2. **Use preflight** functions to validate Google credentials
3. **Enable logging** to track export failures
4. **Test with one-time exports** before creating permanent destinations
5. **Use column mapping** to ensure data consistency
6. **Share Google resources** with service account email
7. **Monitor retry attempts** and adjust timeouts
8. **Use webhooks** for real-time integrations with Zapier/Make

## Support

For issues or questions:
- Check logs in `/var/log/worker/` or CloudWatch
- Verify environment variables are set
- Test with simple payloads first
- Review error messages for specific issues
