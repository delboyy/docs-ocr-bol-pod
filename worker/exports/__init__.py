from worker.exports.mapping import apply_mapping
from worker.exports.webhook import send_webhook, WebhookExportError

# Legacy Google Sheets (will be replaced by new exporter)
from worker.exports.google_sheets import (
    append_row as send_google_sheets,
    GoogleSheetsExportError as GoogleSheetsLegacyError,
    preflight_google_sheets as preflight_google_sheets_legacy,
)

# New exporters
from worker.exports.google_sheets_exporter import (
    export_to_sheets,
    GoogleSheetsExportError,
    preflight,
)
from worker.exports.google_docs_exporter import (
    export_to_docs,
    GoogleDocsExportError,
)
from worker.exports.email_exporter import (
    send_email,
    EmailExportError,
)

__all__ = [
    "apply_mapping",
    # Webhook
    "send_webhook",
    "WebhookExportError",
    # Google Sheets (legacy - kept for backward compatibility)
    "send_google_sheets",
    "GoogleSheetsLegacyError",
    "preflight_google_sheets_legacy",
    # Google Sheets (new)
    "export_to_sheets",
    "GoogleSheetsExportError",
    "preflight",
    # Google Docs
    "export_to_docs",
    "GoogleDocsExportError",
    # Email
    "send_email",
    "EmailExportError",
]
