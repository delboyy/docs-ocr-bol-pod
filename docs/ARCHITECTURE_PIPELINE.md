# Architecture & Pipeline Blueprint (Build Plan)

## System layout (simple)
- **API (FastAPI)**: receives uploads / webhooks, serves UI, exports CSV/Sheets.
- **Worker (Celery + Redis)**: runs OCR, extraction, validation, dedupe, exports.
- **DB (Postgres)**: companies, users, documents, extracted fields, audit logs.
- **Object Storage (Cloudflare R2 or S3)**: stores original docs + thumbnails + exports.
- **Frontend (Next.js or simple React)**: review/approval UI + exports.

## Pipeline (end-to-end)

### 0) Intake (3 inputs)
A) Web upload:
- user uploads image/PDF
- API stores file → creates Document record

B) Email forward:
- inbound email with attachment → API endpoint (via provider webhook) → store file

C) WhatsApp Cloud API:
- WhatsApp webhook receives media message
- API calls Meta “media download” endpoint → stores file
- links sender phone number to a company (via onboarding code)

### 1) Storage
- Save original file to Object Storage
- Create immutable audit entry: {doc_id, uploader, timestamp, source}

### 2) Duplicate detection (before expensive OCR)
- Exact hash (SHA-256)
- Perceptual hash (pHash) for near-duplicates
- If high similarity: mark “duplicate_suspected” and route to review

### 3) OCR + layout extraction
Primary: **PaddleOCR 3.x PP-StructureV3**
- outputs text + structure (reading order, tables, markdown/json)

Fallback: **Surya**
- good multilingual document OCR and layout/read order

### 4) Field extraction to strict schema (LLM step)
Inputs:
- OCR text
- (optional) structured markdown/json
Outputs:
- strict JSON that matches the schema, e.g.:
  - vendor_name
  - invoice_number
  - date
  - currency
  - subtotal
  - vat_amount
  - total
  - supplier_trn (if present)
  - doc_type (tax invoice / simplified / receipt / credit note)
  - notes / flags

Implementation:
- Use a “JSON-only” extraction prompt
- Enforce schema with Pydantic validation
- Retry once with “fix invalid JSON” prompt if it fails

### 5) Validation + confidence scoring
Compute a confidence score from:
- OCR confidence (if available)
- VAT math checks:
  - subtotal + vat ≈ total (tolerance)
- Required fields checks (based on doc_type)
- LLM self-check:
  - ask model to confirm totals + critical fields exist in OCR text

Routing:
- High confidence + checks pass → auto-approve
- Medium → needs human review
- Low or VAT math fails → must review

### 6) Human-in-the-loop review UI
Show:
- document preview
- extracted fields (editable)
- highlighted “why flagged” reasons (missing TRN, math mismatch, duplicate suspected)
Actions:
- approve
- edit and approve
- mark duplicate
- reject

### 7) Export
- CSV export (per date range, per company)
- Google Sheets export (append rows)
- Drive evidence pack (optional):
  - store original doc + JSON + approval log

## Recommended tool choices (MVP defaults)
- FastAPI + Uvicorn
- Postgres
- Celery + Redis
- Cloudflare R2 (cheap storage, zero egress) or AWS S3
- PaddleOCR 3.x + Surya fallback
- LLM: start hosted for accuracy; keep interface to swap to local later

## Deployment (MVP-friendly)
- One small VM (API + worker) + managed Postgres
- Redis on same VM (MVP) or managed
- Object storage external (R2/S3)

## Risk calls (what to avoid early)
- Self-hosting DeepSeek-OCR for MVP: setup can be fragile (vLLM/nightly dependencies) and generally needs solid GPU to be worth it.
- One WhatsApp number per client: painful onboarding + scaling issues. Start with one number.
