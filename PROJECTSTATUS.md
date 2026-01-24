# Project Status: Receipt Autopilot (UAE)

**Last Updated:** 2026-01-23 (Docling-first pipeline + R2 storage + export framework + MVP UI + Google Sheets auto-export)

This document is the single source of truth for current behavior, how the system works, and how to run it. Keep it updated as changes land.

---

## Current State Summary

### Core Architecture ✅
- API + Worker separated: API enqueues Celery tasks **by name only** (`worker.tasks.process_document`), never imports worker code.
- Worker owns extraction dependencies (Docling, OCR libs); API stays slim.
- psycopg v3 only; SQLAlchemy URL uses `postgresql+psycopg://`.

### Extraction (Docling-first) ✅
- Extraction interface lives in `worker/extractors/*`.
- `ExtractResult` includes `text`, `markdown`, `tables`, `meta`.
- Docling handles PDFs/images; PaddleOCR is **not** in critical path (optional future fallback).
- PDF OCR is configurable via `DOCLING_PDF_OCR` (default enabled).

### Storage (Cloudflare R2 default) ✅
- Default backend is S3-compatible (Cloudflare R2).
- Local storage is optional (`STORAGE_BACKEND=local`) for dev only.
- Object paths (R2 keys):
  - `originals/<company_id>/<doc_id>/<filename>`
  - `extractions/<company_id>/<doc_id>/text.txt`
  - `extractions/<company_id>/<doc_id>/document.md`
  - `extractions/<company_id>/<doc_id>/tables.json`
  - `outputs/<company_id>/<doc_id>/extracted.json`
  - `outputs/<company_id>/<doc_id>/exports/<destination_id>/<payload_hash>.json`

### Export Framework ✅
- DB tables: `export_destinations`, `export_templates`, `export_runs`.
- Mapping engine supports dot-path mapping + transforms: `default`, `round`, `date_format`.
- Webhook exporter with retries; Google Sheets exporter (Service Account).
- Export runs are idempotent by payload hash and de-duplicated per (doc, destination).

### Google Sheets Auto-Export ✅
- Google Sheets exporter implemented (Service Account auth).
- Destination config stored in `export_destinations.config_json`.
- Auto-export triggers after document status = `processed` when `auto_export=true`.
- Export runs store `result_json` (updatedRange/row info).

### Observability ✅
- Structured `S3_EVENT` logs for GET/PUT/HEAD + stage cache hit/miss.
- Per-document counters stored in `documents.meta`: `get_count`, `put_count`, `head_count`, cache hit/miss.
- End-of-task log line: `S3_COUNTS doc_id=... get=.. put=.. head=.. stage_hit=.. stage_miss=..`.
- Timings stored in `documents.meta.timings`: `s3_get_ms`, `s3_put_ms`, `docling_ms`, `llm_ms`, `validate_ms`, `export_ms`.

### MVP UI ✅
- Single-page HTML UI served at `/` by the API container.
- Upload → poll status → download artifacts → trigger export flow supported.
- Google Sheets setup section (spreadsheet ID, sheet name, auto-export toggle).

---

## How It Works (End-to-End Flow)

1) **Upload**
   - API receives file via multipart upload.
   - Upload streamed to R2 (single PUT).
   - DB record created for `documents`.
   - API enqueues `worker.tasks.process_document` by name.

2) **Process (Worker)**
   - Worker downloads file once to `/tmp` (single GET).
   - Docling extracts text/markdown/tables.
   - Artifacts uploaded to R2:
     - `text.txt`, `document.md`, `tables.json`, `extracted.json`
   - DB `documents` updated to `processed` with `meta` (timings + counts).

3) **Export**
   - Worker loads export destinations for the company.
   - Applies mapping template to `extracted.json`.
   - Sends payload to destination (webhook).
   - Stores payload copy in R2 and records `export_runs`.

4) **Artifacts**
   - API provides presigned URLs via `/api/v1/documents/{doc_id}/artifacts`.
   - Optional direct download via `/api/v1/documents/{doc_id}/download?name=...`.
   - Local backend supports direct streaming downloads (no presigned URLs).

---

## Key API Endpoints

### Core
- `POST /api/v1/documents/upload` (multipart upload)
- `GET /api/v1/documents/{doc_id}` (status + metadata)
- `GET /api/v1/documents/{doc_id}/artifacts` (presigned URLs)
- `GET /api/v1/documents/{doc_id}/download?name=...` (presigned or streamed)

### Export
- `POST /api/v1/documents/{doc_id}/export` (enqueue export)
- `GET /api/v1/exports/{export_run_id}` (export status)

### Utilities
- `GET /api/v1/companies/default` (dev helper)
- `POST /api/v1/companies/default/destination/google_sheets` (set default Sheets destination)

---

## Environment Variables (Required for R2)

- `STORAGE_BACKEND=s3`
- `S3_ENDPOINT_URL=https://<ACCOUNT_ID>.r2.cloudflarestorage.com`
- `S3_BUCKET=<bucket>`
- `S3_ACCESS_KEY_ID=<key>`
- `S3_SECRET_ACCESS_KEY=<secret>`
- `S3_REGION=auto`
- `S3_FORCE_PATH_STYLE=true`

Optional dev-only:
- `STORAGE_BACKEND=local`
- `LOCAL_STORAGE_DIR=./storage`

Docling tuning:
- `DOCLING_PDF_OCR=true|false` (default `true`)

Google Sheets:
- `GOOGLE_SERVICE_ACCOUNT_JSON` (raw JSON) or `GOOGLE_SERVICE_ACCOUNT_B64` (base64)

---

## How To Run (Local Dev)

### 1) Start services
```
docker compose up -d --build
```

### 2) Apply migrations
```
docker compose exec -T api alembic upgrade head
```

### 3) Smoke test (end-to-end)
```
SMOKE_SKIP_BUILD=1 ./scripts/smoke_test_e2e.sh
python scripts/parse_s3_events.py
```

### Fast verify helper
```
SMOKE_SKIP_BUILD=1 ./scripts/verify_local.sh
```

### 4) Open MVP UI
- Visit `http://localhost:8000/`

---

## Database & Migrations

- Canonical migrations live in `alembic/versions`.
- Current head: `005_export_auto_result`.
- Apply with:
```
docker compose exec -T api alembic upgrade head
```

Backups created during migration canonicalization:
- `alembic/versions_backup/<timestamp>/`
- `db/migrations/versions_backup/<timestamp>/`

---

## Docker Compose Notes

- Worker runs on `linux/amd64` to match Docling deps.
- Worker cache mounted to preserve models across runs (avoid rebuild bloat).
- `.dockerignore` keeps images lean.

---

## Storage + Artifact Retention

- Originals and `extracted.json` are retained.
- Intermediate artifacts (`text`, `markdown`, `tables`) are optional / TTL-ready (config flags in `api/config.py`, `worker/config.py`).
- R2 lifecycle rules can enforce TTL on intermediates (optional).

---

## Validation Status

### Latest Validation (2026-01-23)
- `docker compose up -d --build`
- `docker compose exec -T api alembic heads` → `005_export_auto_result`
- `docker compose exec -T api alembic upgrade head`
- `SMOKE_SKIP_BUILD=1 ./scripts/smoke_test_e2e.sh` → processed + export success
- `python scripts/parse_s3_events.py` → SOURCE_GET=1, PUT=5 for latest doc_id

---

## Known Constraints / Observations

- Docling pulls large dependencies and downloads models on first run.
- Export webhook must be reachable from the worker container.
- R2 can return `RequestTimeTooSkewed` if system time is off; keep host time in sync.
- OCR brace escaping added to prevent prompt format crashes on `{}` in text.

---

## Key Files (Orientation)

- API: `api/main.py`, `api/routers/documents.py`, `api/routers/exports.py`, `api/routers/companies.py`
- Worker: `worker/tasks/process_document.py`, `worker/tasks/export_document.py`, `worker/extractors/*`
- Storage: `storage/s3_client.py`, `storage/local_client.py`
- Migrations: `alembic/versions/*`
- Scripts: `scripts/smoke_test_e2e.sh`, `scripts/parse_s3_events.py`

---

## Success Criteria (Current)

- [x] API does not import worker code.
- [x] Worker owns extraction deps (Docling).
- [x] psycopg v3 only; SQLAlchemy URL uses `postgresql+psycopg://`.
- [x] R2 is default storage backend; local dev optional.
- [x] Export framework + webhook exporter + idempotent export runs.
- [x] Google Sheets exporter + auto-export support.
- [x] Observability for S3 ops and per-doc counters.
- [x] MVP UI at `/` with upload + download + export.

---

## Next Steps (Optional)

- Add R2 lifecycle rules for intermediate artifacts.
- Add UI polish (progress, inline error details).
