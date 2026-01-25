# Build Plan: Logistics OCR Platform

**Target:** 3 days until first demo call (Wednesday)

## Workflows to Build
1. **BOL/POD Capture** (Priority 1 - Fastest MVP)
2. **Freight Claims Assistant** (Priority 2 - Quick win)

## Architecture

### Core Platform (Already Exists in docs-ocr)
- ✅ FastAPI backend
- ✅ Celery + Redis workers
- ✅ Postgres DB
- ✅ S3-compatible storage (R2)
- ✅ PaddleOCR + Docling extraction
- ✅ LLM integration (OpenAI/Anthropic)
- ✅ Export framework (CSV/JSON/PDF)
- ✅ Audit trail

### What We're Adding

#### 1. New Extraction Schemas

**`BillOfLadingExtraction`**
- bol_number
- shipper_name
- consignee_name
- notify_party
- vessel
- voyage_number
- port_of_loading
- port_of_discharge
- packages_count
- package_type
- goods_description
- gross_weight
- measurement
- carrier
- date
- special_instructions

**`ProofOfDeliveryExtraction`**
- shipment_reference
- carrier
- delivered_to
- delivery_address
- delivery_date
- delivery_time
- condition
- signature_name
- signer_id
- comments

**`FreightClaimExtraction`**
- claim_type (damage/loss/shortage)
- claim_reference
- shipment_reference
- bol_number
- carrier
- vessel
- voyage
- incident_date
- incident_location
- nature_of_damage
- claimed_amount
- currency
- claimant_contact
- carrier_contact

#### 2. Document Routing Logic
```
Input Document → Classify → Route to Extraction Schema
- Invoice → FreightInvoiceExtraction
- BOL → BillOfLadingExtraction
- POD → ProofOfDeliveryExtraction
- Claim → FreightClaimExtraction
- Quote → QuoteRequestExtraction
```

#### 3. Case Manager (For Claims)
- `claims` table in DB
- Fields: case_id, shipment_ref, carrier, status, documents[], created_at, updated_at
- Status workflow: draft → reviewing → submitted → approved/denied

#### 4. Updated Prompts
- `prompts/bol_extraction.md` - For Bill of Lading
- `prompts/pod_extraction.md` - For Proof of Delivery
- `prompts/claim_extraction.md` - For Freight Claims

#### 5. Export System (Dual Export)
**API Export:**
- JSON REST API endpoints
- CSV download
- PDF report generation
- Webhook support (for Zapier/Make integration)

**Google Workspace Export:**
- Google Sheets auto-append (service account)
- Google Docs template generation
- Doc sharing links
- Email-based export (demo-ready without API)

#### 6. Validation Rules
- BOL completeness check (required fields present)
- POD signature verification
- Claim completeness checklist (BOL, POD, invoice, photos present)
- Export validation (credentials, permissions, sheet access)

## Files to Create/Modify

### New Files
- `worker/models.py` - Add: BillOfLadingExtraction, ProofOfDeliveryExtraction, FreightClaimExtraction
- `worker/prompts/bol_extraction.md`
- `worker/prompts/pod_extraction.md`
- `worker/prompts/claim_extraction.md`
- `worker/exports/google_sheets_exporter.py` - Google Sheets integration
- `worker/exports/google_docs_exporter.py` - Google Docs integration
- `worker/exports/email_exporter.py` - Email-based export
- `api/routers/bol.py` - BOL endpoints
- `api/routers/pod.py` - POD endpoints
- `api/routers/claims.py` - Claims endpoints
- `api/routers/exports.py` - Export endpoints (API + Google)
- `tests/test_bol_extraction.py` - BOL extraction tests
- `tests/test_pod_extraction.py` - POD extraction tests
- `tests/test_claim_extraction.py` - Claims extraction tests
- `tests/test_exports.py` - Export functionality tests

### Modified Files
- `worker/tasks/extract.py` - Add routing logic for BOL/POD/Claims
- `worker/tasks/export_document.py` - Add dual export routing
- `api/routers/documents.py` - Add classification endpoint
- `worker/config.py` - Add Google credentials config
- `alembic/versions/` - Add DB migration for claims table + export_runs table
- `requirements-worker.txt` - Add gspread, google-auth-httplib2
- `requirements-api.txt` - Add any additional API deps

## Test Documents Created
✅ `test-docs/bol/sample_bol.txt`
✅ `test-docs/pod/sample_pod.txt`
✅ `test-docs/claims/sample_claim.txt`
✅ `test-docs/invoice/sample_invoice.txt`
✅ `test-docs/quote/sample_quote_request.txt`

## Testing Requirements
**Each component must have tests:**
- Unit tests for extraction schemas
- Integration tests for API endpoints
- E2E tests for document flow (upload → extract → export)
- Mock tests for external APIs (Google Sheets)

## Next Steps (Before Spawning Sub-Agents)

1. Review this BUILD_PLAN.md with Merlin ✅
2. Get approval to proceed
3. Spawn sub-agents for:
   - Extraction schema creation
   - Prompt engineering
   - Database migrations
   - API endpoints
   - Export system (both API and Google Docs)
   - Tests for all components
4. Run tests → verify nothing breaks
5. Create SUMMARY.md showing what works and test results
6. Wait for Merlin review from dinner

## "Code Rabbit" Setup

**Purpose:** Code review workflow before committing to main

**Process:**
1. Work in feature branch: `feature/bol-pod-capture`
2. Sub-agents create code
3. Code is staged but NOT committed
4. Merlin reviews changes via: `git diff`
5. Merlin approves → Commit → Push to feature branch
6. Create PR for merge to main

**Command to review:**
```bash
cd /home/ubuntu/clawd/docs-ocr-cloned
git diff --cached
```
