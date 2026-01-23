# Architecture Decisions (Receipt Autopilot)

## Table Structures

### Company
| Field | Type | Rationale |
|-------|------|-----------|
| id | PK | Standard auto-increment primary key |
| name | VARCHAR(255) | Company display name, unique per tenant |
| created_at | TIMESTAMPTZ | Audit trail for onboarding |

**Decision**: Minimal company table for MVP - focuses on multi-tenant isolation. Additional fields (TRN, billing, etc.) can be added later.

### Document
| Field | Type | Rationale |
|-------|------|-----------|
| id | PK | Standard auto-increment primary key |
| company_id | FK | Multi-tenant isolation via foreign key |
| source | VARCHAR(50) | Track intake channel (web/email/whatsapp) for analytics |
| status | VARCHAR(50) | Workflow state machine (pending → processing → awaiting_review → approved/rejected/duplicate) |
| file_path | VARCHAR(512) | S3/R2 object path (original doc stored externally) |
| sha256 | VARCHAR(64) | Exact hash for duplicate detection (exact matches) |
| phash | VARCHAR(64) | Perceptual hash for near-duplicate detection (ImageHash) |
| created_at | TIMESTAMPTZ | Ingestion timestamp for sorting/exports |
| updated_at | TIMESTAMPTZ | Last-modified timestamp for status transitions |

**Decision**: Immutable file path and hashes; status and updated_at mutable. Source field enables analytics on channel performance. Both SHA-256 and pHash support two-stage dedupe (exact + fuzzy).

### ExtractionResult
| Field | Type | Rationale |
|-------|------|-----------|
| id | PK | Standard auto-increment primary key |
| doc_id | FK | Link to source document |
| version | INTEGER | Support field edits by users (v1 = AI, v2 = edited, etc.) |
| fields | JSON | Stores extracted fields matching `docs/DATA_SCHEMA.json` |
| confidence | FLOAT | 0-1 score for auto-approval routing |
| flags | JSON | List of reasons (missing_trn, vat_mismatch, duplicate_suspected) |
| created_at | TIMESTAMPTZ | When this version was created |

**Decision**: JSON for fields and flags to stay schema-agnostic to `DATA_SCHEMA.json` evolution. Versioning enables audit trail of human edits.

### AuditLog
| Field | Type | Rationale |
|-------|------|-----------|
| id | PK | Standard auto-increment primary key |
| doc_id | FK | Link to document being logged |
| event_type | VARCHAR(100) | Event name (uploaded, deduped, ocr_completed, approved, rejected) |
| event_data | JSON | Structured details (e.g., {"user_id": 123, "previous_status": "awaiting_review"}) |
| created_at | TIMESTAMPTZ | When the event occurred |

**Decision**: Flexible JSON event_data to accommodate varied payloads across pipeline stages without schema churn.

## Indexing Rationale

| Index | Purpose |
|-------|---------|
| `documents.company_id` | Fast filtering per-tenant for document lists, exports |
| `documents.status` | Dashboard queries (show "awaiting_review", etc.) |
| `documents.sha256` | O(1) exact duplicate detection at intake |
| `extraction_results.doc_id` | Join efficiency when loading document + latest extraction |

**Decision**: B-tree indexes (default) for equality/inequality queries. SHA-256 is unique but not enforced as PK to allow multiple docs with same file (e.g., re-upload). pHash not indexed in MVP - fuzzy search done in dedupe task with distance calculation.

## Task Queue Topology

### Broker & Backend
- **Broker**: Redis (pub/sub for task distribution)
- **Backend**: Redis (result storage, Celery flower-friendly)

**Decision**: Single Redis instance for MVP simplicity. Production may separate broker/backend or use RabbitMQ.

### Task Definitions (Stubs)

| Task | Purpose | Dependencies |
|------|---------|--------------|
| `process_document` | Orchestrator: chains dedupe → ocr → extract → validate | Calls other tasks via chain |
| `dedupe` | Compute hashes, check existing docs, update status | None (runs immediately after upload) |
| `ocr` | Run PaddleOCR, fallback to Surya, return text/structure | `dedupe` |
| `extract` | Call LLM with strict JSON prompt, return fields | `ocr` |
| `validate` | Check VAT math, compute confidence, set status | `extract` |

**Decision**: Chain pattern (`dedupe | ocr | extract | validate`) ensures sequential execution per document. Parallelism across documents via Celery worker pool.

### Task Routing (Future)
- Dedicated queues for heavy tasks (OCR, LLM) vs light (dedupe, validate)
- Priority queues for urgent re-processes

## Datetime Handling

All datetime fields use `TIMESTAMPTZ` (Postgres) or `DateTime(timezone=True)` (SQLAlchemy). Default is UTC via `NOW()` or `datetime.now(timezone.utc)`.

**Decision**: Avoid timezone ambiguity. UTC everywhere for consistency across regions.

## JSON Field Strategy

`fields` and `flags` in `ExtractionResult`, and `event_data` in `AuditLog`, use Postgres JSONB for efficient indexing/querying if needed.

**Decision**: JSONB for storage flexibility; add GIN indexes if query patterns emerge (e.g., find all docs with flag "duplicate_suspected").

## Future Extensions

1. **Users table**: Auth, per-company permissions
2. **Exports table**: Track CSV/Sheets jobs, status, retry logic
3. **Webhooks table**: Store outgoing webhook configs (e.g., send to Xero after approval)
4. **File metadata table**: Thumbnail paths, MIME type, page count for PDFs
5. **Deduplication candidates table**: Cache near-duplicate pairs for review UI
