# Setup and Testing Guide

This guide explains the minimum steps to run the system locally and verify the end-to-end pipeline.

## Prerequisites
- Python 3.11
- Docker + Docker Compose (optional, for running services in containers)
- PostgreSQL (local) or Docker Postgres
- Redis (local) or Docker Redis
- S3/R2 bucket + credentials (real storage is required for OCR)
- Requirements files:
  - `requirements-api.txt` (API container)
  - `requirements-worker.txt` (worker container)
  - `requirements-all.txt` (backup)

## 1) Environment setup
1. Copy environment file:
   ```bash
   cp .env.example .env
   ```
2. Fill required values in `.env`:
   - `API_SECRET_KEY`
   - `DATABASE_URL`
   - `REDIS_URL`
   - `STORAGE_ENDPOINT`
   - `STORAGE_ACCESS_KEY_ID`
   - `STORAGE_SECRET_ACCESS_KEY`
   - `STORAGE_BUCKET_NAME`
   - `LLM_PROVIDER`
   - `LLM_API_KEY`
   - `LLM_MODEL`

## 2) Database setup
If you run Postgres locally:
```bash
createdb receipt_autopilot
```

Run migrations:
```bash
source venv/bin/activate
alembic upgrade head
```

Seed a test company (used by smoke tests):
```bash
psql postgres -U postgres -d receipt_autopilot -c "
  INSERT INTO companies (id, name, created_at)
  VALUES ('00000000-0000-0000-0000-000000000001', 'Test Company LLC', NOW());
"
```

## 3) Storage setup
Create a bucket in S3/R2 and add the credentials to `.env`.  
The worker downloads objects from storage before OCR, so storage must be real.

Optional quick sanity check (from your local machine):
```bash
python - <<'PY'
import boto3, os
from dotenv import load_dotenv
load_dotenv()
s3 = boto3.client(
    "s3",
    endpoint_url=os.environ["STORAGE_ENDPOINT"],
    aws_access_key_id=os.environ["STORAGE_ACCESS_KEY_ID"],
    aws_secret_access_key=os.environ["STORAGE_SECRET_ACCESS_KEY"],
)
bucket = os.environ["STORAGE_BUCKET_NAME"]
print("Buckets:", [b["Name"] for b in s3.list_buckets().get("Buckets", [])])
print("Target bucket exists:", bucket)
PY
```

## 4) Run locally (no Docker)
Start Redis:
```bash
redis-server
```

Start API:
```bash
source venv/bin/activate
uvicorn api.main:app --reload --host 0.0.0.0 --port 8000
```

Start worker (new terminal):
```bash
source venv/bin/activate
celery -A worker.celery_app worker --loglevel=info --concurrency=2
```

## 5) Run with Docker
```bash
make up
make migrate
```

## 6) Smoke test (end-to-end)
Run the async smoke test:
```bash
pytest tests/integration/test_smoke.py -v -s
```

Expected behavior:
- `POST /api/v1/documents/upload` returns a UUID `id`.
- Worker downloads the file from storage, runs OCR + extraction.
- Document status ends as `processed` or `needs_review`.
- CSV export returns rows without error.

## 7) Manual curl test
Upload a sample fixture:
```bash
curl -X POST http://localhost:8000/api/v1/documents/upload \
  -F "file=@tests/fixtures/sample_receipt_simple.png" \
  -F "source=web" \
  -H "X-Company-Id: 00000000-0000-0000-0000-000000000001"
```

Fetch document:
```bash
curl http://localhost:8000/api/v1/documents/<DOC_ID> \
  -H "X-Company-Id: 00000000-0000-0000-0000-000000000001"
```

Export CSV:
```bash
curl http://localhost:8000/api/v1/export/csv \
  -H "X-Company-Id: 00000000-0000-0000-0000-000000000001" \
  -o output.csv
```

## Notes
- The pipeline expects real object storage; local file paths will not work.
- If OCR fails, the document status will become `failed` and `error_message` will be set.
