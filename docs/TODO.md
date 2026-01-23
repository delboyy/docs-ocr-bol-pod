# Manual TODO List: Receipt Autopilot (UAE)

**Last Updated:** 2025-01-17 (Post-Stabilization Pass)

---

## ✅ Completed by Agents (2025-01-17)

The following items were automatically fixed by sub-agents:

- ✅ **FIX 1: UUID ID Unification** - Migration 002 created, all models updated to use UUID
- ✅ **FIX 2: Import Path + Schema** - Import fixed, all queries UUID-aware
- ✅ **FIX 3: Celery DB Session** - SessionLocal added to all tasks, sessions properly managed
- ✅ **FIX 4: Dependency Alignment** - Python 3.11 pinned, all versions fixed
- ✅ **FIX 5: Fixtures + Smoke Test** - 3 sample fixtures, golden outputs, smoke test created

---

## Remaining Manual Tasks

### Priority 1: Environment Setup (Required Before Any Testing)

#### 1.1 Create Environment File
- [ ] Copy `.env.example` to `.env`
- [ ] Fill in the following required variables:
  ```
  # API Configuration
  API_SECRET_KEY=<generate a random 32+ character string>
  
  # Database (for local dev)
  DATABASE_URL=postgresql://postgres:postgres@localhost:5432/receipt_autopilot
  
  # Redis (for local dev)
  REDIS_URL=redis://localhost:6379/0
  
  # R2/S3 Storage
  STORAGE_ENDPOINT=https://<your-account-id>.r2.cloudflarestorage.com
  STORAGE_ACCESS_KEY_ID=<your-r2-access-key-id>
  STORAGE_SECRET_ACCESS_KEY=<your-r2-secret>
  STORAGE_BUCKET_NAME=<your-bucket-name>
  
  # LLM Provider (choose ONE)
  LLM_PROVIDER=openai
  LLM_API_KEY=sk-<your-openai-key>
  # OR
  LLM_PROVIDER=anthropic
  LLM_API_KEY=sk-ant-<your-anthropic-key>
  LLM_MODEL=gpt-4o-mini  # or claude-3-5-haiku-20241022
  ```

#### 1.2 R2/S3 Bucket Setup
- [ ] Create R2 bucket (e.g., `receipt-autopilot-docs`)
- [ ] Generate API key with read/write permissions
- [ ] Update `.env` with bucket endpoint, access key, and secret
- [ ] Verify bucket connection: test upload small file

#### 1.3 LLM API Key
- [ ] Get OpenAI API key from https://platform.openai.com/api-keys
  - OR get Anthropic API key from https://console.anthropic.com/
- [ ] Add to `.env`
- [ ] Optional: Test API key works with simple curl/test call

---

### Priority 2: Database Setup

#### 2.1 PostgreSQL Setup (Local Development)
- [ ] Start PostgreSQL: `brew services start postgresql@14` (if not running)

#### 2.2 Run Database Migrations
- [ ] Activate venv: `source venv/bin/activate`
- [ ] Run migrations: `alembic upgrade head`
  - This will run both 001_initial (dropped) and 002_convert_to_uuid
- [ ] Verify tables created: `psql postgres -U postgres -d receipt_autopilot -c "\dt"`

#### 2.3 Seed Test Company
- [ ] Create a test company for smoke test:
  ```bash
  psql postgres -U postgres -d receipt_autopilot -c "
    INSERT INTO companies (id, name, created_at) 
    VALUES ('00000000-0000-0000-0000-000000000001', 'Test Company LLC', NOW());
  "
  ```
  - Note: This UUID `00000000-0000-0000-0000-000000000001` is what the smoke test uses
  - Alternative: Update smoke test to NOT hardcode company UUID

---

### Priority 3: Local Testing (Before Docker)

#### 3.1 Start Required Services
- [ ] Start Redis: `redis-server` or `brew services start redis`
- [ ] Start PostgreSQL: `brew services start postgresql@14`
- [ ] Verify both services are running:
  ```bash
  redis-cli ping
  psql -U postgres -d receipt_autopilot -c "SELECT 1;"
  ```

#### 3.2 Test API Server
- [ ] Activate venv: `source venv/bin/activate`
- [ ] Start API server:
  ```bash
  uvicorn api.main:app --reload --host 0.0.0.0 --port 8000
  ```
- [ ] Test health endpoint: `curl http://localhost:8000/health`
- [ ] Test DB health: `curl http://localhost:8000/health/db`
- [ ] Test Redis health: `curl http://localhost:8000/health/redis`

#### 3.3 Test Worker
- [ ] In a new terminal (activate venv):
  ```bash
  celery -A worker.celery_app worker --loglevel=info
  ```
- [ ] Verify worker connects to Redis and database

#### 3.4 Manual End-to-End Test
- [ ] Upload a sample document:
  ```bash
  curl -X POST http://localhost:8000/documents/upload \
    -F "file=@tests/fixtures/sample_receipt_simple.png" \
    -F "source=web" \
    -H "X-Company-Id: 00000000-0000-0000-0000-000000000001"
  ```
- [ ] Note: returned `doc_id` will be a UUID string
- [ ] Check document status: `curl http://localhost:8000/documents/{doc_id}`
- [ ] Monitor worker logs for processing progress
- [ ] Wait for processing to complete (status should change from "processing")
- [ ] Approve document (if needed):
  ```bash
  curl -X POST http://localhost:8000/documents/{doc_id}/approve \
    -H "X-Company-Id: 00000000-0000-0000-0000-000000000001" \
    -H "Content-Type: application/json" \
    -d '{"extraction": {"vendor_name": "Test Vendor", ...}}'
  ```
- [ ] Export CSV:
  ```bash
  curl "http://localhost:8000/export/csv?status=approved" -o output.csv
  ```
- [ ] Verify CSV contents are correct

---

### Priority 4: Docker Deployment

#### 4.1 Build Docker Images
- [ ] Update `.env` with production-style database URL (uses postgres container)
- [ ] Build images:
  ```bash
  docker-compose build
  ```
- [ ] Verify build completes without errors

#### 4.2 Start Docker Compose Services
- [ ] Start all services:
  ```bash
  docker-compose up -d
  ```
- [ ] Check service status: `docker-compose ps`
- [ ] View logs: `docker-compose logs -f`

#### 4.3 Initialize Database in Docker
- [ ] Run migrations:
  ```bash
  docker-compose exec api alembic upgrade head
  ```
- [ ] Create test company:
  ```bash
  docker-compose exec api python -c "
  from db.models import Company
  from db.engine import SessionLocal
  db = SessionLocal()
  company = Company(id='00000000-0000-0000-0000-000000000001', name='Test Company LLC')
  db.add(company)
  db.commit()
  print(f'Company ID: {company.id}')
  db.close()
  "
  ```

#### 4.4 Test Docker Deployment
- [ ] Run same manual tests as section 3.4, but targeting Docker
- [ ] Verify data persists across container restarts

---

## Known Issues - All Now Fixed ✅

### Previously Reported Issues (Now Resolved):
- ✅ **ID Type Mismatch** - Unified to UUID across DB/models/API/tasks
- ✅ **Import Path Error** - Fixed in documents router
- ✅ **Celery Worker DB Session** - SessionLocal added to all tasks
- ✅ **Python/Dep Drift** - Docker (3.11) and local (3.13) aligned via pinned deps
- ✅ **Sample Fixtures** - 3 fixtures created
- ✅ **pHash Computation Error** - Fixed to use `average_hash.fromhex()` properly

### No Remaining Code Blockers
- All code changes from PM's fix plan have been applied
- System is ready for manual setup and testing

---

## Requirements Alignment Notes (Added 2025-01-17)

### Local (macOS M1) Requirements
- [ ] Use `paddlepaddle==2.6.1` with `paddleocr==2.7.0.3`
- [ ] Pin `numpy==1.26.4` (Paddle 2.x requires NumPy 1.x)
- [ ] Keep `PyMuPDF==1.21.0` to satisfy PaddleOCR constraints

### Linux VPS Check (Before Production)
- [ ] Verify `paddlepaddle==2.6.1` wheels install cleanly on target Linux
- [ ] If GPU is needed, switch to `paddlepaddle-gpu` and re-test OCR

---

## Questions to Discuss with Project Manager

1. **Storage**: Are we using Cloudflare R2 or AWS S3?
2. **LLM Provider**: OpenAI or Anthropic (or both)?
3. **Database**: Local PostgreSQL for now, or managed service?
4. **Authentication**: Simple API key for MVP or OAuth?
5. **Deployment**: Where will this be hosted? (AWS, GCP, DigitalOcean, etc.)
6. **WhatsApp**: When should we start WhatsApp Cloud API integration?
7. **Email Intake**: Which email provider? (SendGrid, SES, Mailgun?)
8. **Testing**: Do you have real UAE invoices/receipts for testing?

---

## Notes for Developer

- Always activate venv before running commands: `source venv/bin/activate`
- Use UUID strings (not integers) for all document/company references
- Check PROJECTSTATUS.md for automated agent progress
- Run tests before committing: `pytest tests/`
- Update PROJECTSTATUS.md after any manual changes

---

## Success Criteria (Milestone 1)

When all items above are complete, Milestone 1 is done if:

- [ ] API server starts without errors
- [ ] Worker connects to Redis and processes documents
- [ ] Upload endpoint accepts files and creates documents with UUID IDs
- [ ] `process_document` task runs successfully end-to-end
- [ ] ExtractionResult rows are created with valid JSON
- [ ] CSV export returns approved documents as CSV
- [ ] Docker Compose starts all services
- [ ] Full E2E flow works: upload → process → extract → export
