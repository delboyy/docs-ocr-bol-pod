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

## BOL (Bill of Lading) endpoints

### POST /api/v1/bol/upload
Upload a BOL document for processing.
Parameters: file (multipart), source (web|email|whatsapp)
Returns: Document object

### GET /api/v1/bol
List BOL documents (filters: status, date range).
Returns: {documents: [], total, page, page_size}

### GET /api/v1/bol/{bol_id}
Get specific BOL document.
Returns: Document object

### GET /api/v1/bol/{bol_id}/status
Get processing status of BOL.
Returns: {bol_id, status, created_at, updated_at, error_message}

### GET /api/v1/bol/{bol_id}/artifacts
Get presigned URLs for BOL artifacts (original, extracted_json, text, markdown, tables).
Returns: {bol_id, artifacts: {}, expires_in_seconds}

### GET /api/v1/bol/{bol_id}/download
Download or get presigned URL for specific artifact.
Parameters: name (original|extracted_json|text|markdown|tables)
Returns: {url} or FileResponse

### POST /api/v1/bol/{bol_id}/export
Export BOL to configured destinations.
Returns: {export_run_id, status, run_ids}

## POD (Proof of Delivery) endpoints

### POST /api/v1/pod/upload
Upload a POD document for processing.
Parameters: file (multipart), source (web|email|whatsapp)
Returns: Document object

### GET /api/v1/pod
List POD documents (filters: status, date range).
Returns: {documents: [], total, page, page_size}

### GET /api/v1/pod/{pod_id}
Get specific POD document.
Returns: Document object

### GET /api/v1/pod/{pod_id}/status
Get processing status of POD.
Returns: {pod_id, status, created_at, updated_at, error_message}

### GET /api/v1/pod/{pod_id}/artifacts
Get presigned URLs for POD artifacts (original, extracted_json, text, markdown, tables).
Returns: {pod_id, artifacts: {}, expires_in_seconds}

### GET /api/v1/pod/{pod_id}/download
Download or get presigned URL for specific artifact.
Parameters: name (original|extracted_json|text|markdown|tables)
Returns: {url} or FileResponse

### POST /api/v1/pod/{pod_id}/export
Export POD to configured destinations.
Returns: {export_run_id, status, run_ids}

## Claims endpoints

### POST /api/v1/claims/create
Create a new freight claim.
Body: {claim_data, description}
Returns: Document object

### POST /api/v1/claims/upload
Upload a claim document for processing.
Parameters: file (multipart), source (web|email|whatsapp)
Returns: Document object

### GET /api/v1/claims
List claims (filters: status, claim_type, date range).
Returns: {claims: [], total, page, page_size}

### GET /api/v1/claims/{claim_id}
Get specific claim.
Returns: Document object with claim data in meta

### GET /api/v1/claims/{claim_id}/status
Get processing status of claim.
Returns: {claim_id, status, created_at, updated_at, error_message, claim_data, extraction}

### PUT /api/v1/claims/{claim_id}
Update claim data, status, or notes.
Body: {claim_data?, status?, notes?}
Returns: Updated Document object

### GET /api/v1/claims/{claim_id}/artifacts
Get presigned URLs for claim artifacts (original, extracted_json, text, markdown, tables).
Returns: {claim_id, artifacts: {}, expires_in_seconds}

### GET /api/v1/claims/{claim_id}/download
Download or get presigned URL for specific artifact.
Parameters: name (original|extracted_json|text|markdown|tables)
Returns: {url} or FileResponse

### POST /api/v1/claims/{claim_id}/export
Export claim to configured destinations.
Returns: {export_run_id, status, run_ids}

## Background tasks (Celery)
- ocr_extract(doc_id)
- llm_extract(doc_id)
- validate_and_score(doc_id)
- export_csv(company_id, range)
