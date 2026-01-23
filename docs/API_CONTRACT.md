# API Contract (Draft)

## Auth + tenancy
- Every request resolves `company_id` (multi-tenant).
- MVP auth can be simple (email magic link) or password.

## Core endpoints

### POST /upload
Upload a receipt/invoice (image or PDF).
Returns: {doc_id}

### POST /webhooks/whatsapp
Receives WhatsApp webhook payload, downloads media, creates document.
Returns: 200 OK

### GET /documents
List documents (filters: date range, status, flags).
Returns: array

### GET /documents/{doc_id}
Get document, extracted fields, flags, audit log.
Returns: document object + extraction

### POST /documents/{doc_id}/approve
Approve extracted fields (optionally edited).
Body: extraction JSON
Returns: updated status

### POST /documents/{doc_id}/mark-duplicate
Mark duplicate; optionally links to original.
Returns: updated status

### GET /export/csv?from=YYYY-MM-DD&to=YYYY-MM-DD
Returns: CSV file

### POST /export/google-sheets
Body: {sheet_id, from, to}
Returns: {rows_appended}

### POST /export/google-drive-evidence
Body: {folder_id, from, to}
Returns: {files_uploaded}

## Background tasks (Celery)
- ocr_extract(doc_id)
- llm_extract(doc_id)
- validate_and_score(doc_id)
- export_csv(company_id, range)
