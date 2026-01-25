# RUNBOOK

## Cloudflare R2 Setup (S3-compatible)

### 1) Create bucket + API keys
- Create an R2 bucket in Cloudflare.
- Create an R2 API token (Access Key ID + Secret Access Key).

### 2) Set env vars (.env or shell)
```bash
export STORAGE_BACKEND=s3
export S3_ENDPOINT_URL=https://<ACCOUNT_ID>.r2.cloudflarestorage.com
export S3_BUCKET=<bucket>
export S3_ACCESS_KEY_ID=<key>
export S3_SECRET_ACCESS_KEY=<secret>
export S3_REGION=auto
export S3_FORCE_PATH_STYLE=true
export DOCLING_PDF_OCR=true
```

### Debug logs (R2 operations)
- Ensure worker logs at INFO (Celery default).
- R2 operations emit `S3_EVENT` logs from a single wrapper.
- Example sequence for a normal run (single-download):
  - `STAGE_CACHE_MISS` for the source key
  - `GET_OBJECT` once for the source key
  - `PUT_OBJECT` for text/markdown/tables (if enabled)
  - `PUT_OBJECT` for `outputs/.../extracted.json`

Parse S3 events:
```bash
./scripts/parse_s3_events.py
```

### Alembic migrations (canonical location)
- Migrations live in `alembic/versions`.
- `alembic upgrade head` should create `export_templates` and `export_destinations`.

### Worker cache volume (Docling/RapidOCR)
- `worker_cache` volume mounts to `/root/.cache` to persist model downloads and reduce rebuild size.

### 3) Optional local dev storage
```bash
export STORAGE_BACKEND=local
export STORAGE_LOCAL_PATH=./storage
```
Local backend uses direct streaming downloads (no presigned URLs).

## Google Sheets Export (Service Account)

### 1) Create Service Account + JSON
- In Google Cloud Console, create a Service Account and download the JSON key.
- Share your target spreadsheet with the service account email (found in the JSON as `client_email`).

### 2) Set env vars
Pick one auth method:
```bash
export GOOGLE_SERVICE_ACCOUNT_JSON='{"type":"service_account", ... }'
# OR
export GOOGLE_SERVICE_ACCOUNT_B64='<base64-json>'
```

Spreadsheet config (for smoke test or UI setup):
```bash
export GOOGLE_SHEETS_SPREADSHEET_ID="<spreadsheet-id>"
export GOOGLE_SHEETS_SHEET_NAME="Sheet1"
```

### 3) Configure default destination (API)
```bash
curl -sS -X POST "http://localhost:8000/api/v1/companies/default/destination/google_sheets" \
  -H "Content-Type: application/json" \
  -d '{
    "spreadsheet_id": "<spreadsheet-id>",
    "sheet_name": "Sheet1",
    "auto_export": true,
    "aliases": { "merchant": "vendor_name", "tax": "vat_amount" },
    "extras_column": "extras_json",
    "include_extras": true,
    "schema_mode": "add_missing",
    "freeze_header": true
  }'
```

If you get permission errors, confirm the sheet is shared with the service account email.

### 4) Aliases + extras_json
- `aliases` lets you map sheet headers (e.g., `merchant`) to extraction fields (e.g., `vendor_name`).
- `extras_column` (default `extras_json`) stores any remaining extracted fields not mapped to headers.
- `include_extras=false` disables extras payloads entirely.

## Local Dev (Apple Silicon)

### Fast verify (no rebuild)
```bash
SMOKE_SKIP_BUILD=1 ./scripts/verify_local.sh
```

### Clean rebuild (full reset)
```bash
docker compose down -v
docker builder prune -af
docker compose build --no-cache
docker compose up -d
```

### Initialize database schema
```bash
docker compose exec -T api alembic upgrade head
```

### Create a test company
```bash
COMPANY_ID=$(python - <<'PY'
import uuid
print(uuid.uuid4())
PY
)
echo "Company ID: $COMPANY_ID"

docker compose exec -T postgres psql -U postgres -d receipt_autopilot \
  -c "insert into companies (id, name, created_at) values ('$COMPANY_ID', 'Test Co', now())"
```

### Create export template + destination (webhook)
Start a local webhook receiver on your host:
```bash
python - <<'PY'
from http.server import BaseHTTPRequestHandler, HTTPServer

class Handler(BaseHTTPRequestHandler):
    def do_POST(self):
        length = int(self.headers.get('Content-Length', 0))
        body = self.rfile.read(length).decode('utf-8')
        print("\n--- Webhook Received ---")
        print(body)
        self.send_response(200)
        self.end_headers()

HTTPServer(('0.0.0.0', 9001), Handler).serve_forever()
PY
```

Insert destination + template:
```bash
TEMPLATE_ID=$(python - <<'PY'
import uuid
print(uuid.uuid4())
PY
)
DEST_ID=$(python - <<'PY'
import uuid
print(uuid.uuid4())
PY
)

docker compose exec -T postgres psql -U postgres -d receipt_autopilot <<SQL
insert into export_templates (id, company_id, name, mapping_json, schema_version, created_at)
values (
  '$TEMPLATE_ID',
  '$COMPANY_ID',
  'Webhook v1',
  '{"fields": {"document_id": {"path": "doc_id"}, "total": {"path": "total", "round": 2}, "date": {"path": "date", "date_format": "%Y-%m-%d"}}}',
  'v1',
  now()
);

insert into export_destinations (id, company_id, type, enabled, config_json, template_id, created_at)
values (
  '$DEST_ID',
  '$COMPANY_ID',
  'webhook',
  true,
  '{"url": "http://host.docker.internal:9001"}',
  '$TEMPLATE_ID',
  now()
);
SQL
```
If you are on Linux, replace `host.docker.internal` with your host IP (e.g. `http://172.17.0.1:9001`).

### Upload a sample document (triggers worker + export)
```bash
curl -sS -X POST "http://localhost:8000/api/v1/documents/upload?source=web" \
  -H "X-Company-Id: $COMPANY_ID" \
  -F "file=@tests/fixtures/sample_receipt_simple.png"
```

### Run deterministic smoke test (includes webhook + export assertion)
```bash
./scripts/smoke_test_e2e.sh
```
If the stack is already up and you want to skip rebuilds:
```bash
SMOKE_SKIP_BUILD=1 ./scripts/smoke_test_e2e.sh
```

### Download artifacts via presigned URLs
```bash
curl -sS -H "X-Company-Id: <company-id>" \
  "http://localhost:8000/api/v1/documents/<doc-id>/artifacts"
```

### MVP UI
- Open: `http://localhost:8000/`
- Flow: upload → status updates → artifact links → trigger export

Expected single-download proof (worker logs):
- API should show no `S3_EVENT GET_OBJECT`
- Worker should show exactly one `GET_OBJECT` for the source `originals/...` key

Smoke test (R2) expected output:
- `Document status=processed` (or `needs_review`)
- `Export status=success` (or `skipped`)
- `R2 counts: {'get_count': 1, 'put_count': <n>, 'head_count': 0, ...}`

### Check logs
```bash
docker compose logs --tail=200 api
docker compose logs --tail=200 worker
```

### Verify artifacts in R2
```bash
python - <<'PY'
import os
import boto3

s3 = boto3.client(
    "s3",
    endpoint_url=os.environ.get("S3_ENDPOINT_URL"),
    aws_access_key_id=os.environ.get("S3_ACCESS_KEY_ID"),
    aws_secret_access_key=os.environ.get("S3_SECRET_ACCESS_KEY"),
    region_name=os.environ.get("S3_REGION", "auto"),
)
resp = s3.list_objects_v2(Bucket=os.environ.get("S3_BUCKET"), Prefix="")
for obj in resp.get("Contents", [])[:20]:
    print(obj["Key"])
PY
```

## VPS (amd64)

### Clean rebuild (full reset)
```bash
docker compose down -v
docker builder prune -af
docker compose build --no-cache
docker compose up -d
```

### Initialize database schema
```bash
docker compose exec -T api alembic upgrade head
```

### Create a test company
```bash
COMPANY_ID=$(python - <<'PY'
import uuid
print(uuid.uuid4())
PY
)
echo "Company ID: $COMPANY_ID"

docker compose exec -T postgres psql -U postgres -d receipt_autopilot \
  -c "insert into companies (id, name, created_at) values ('$COMPANY_ID', 'Test Co', now())"
```

### Upload a sample document
```bash
curl -sS -X POST "http://<your-host>:8000/api/v1/documents/upload?source=web" \
  -H "X-Company-Id: $COMPANY_ID" \
  -F "file=@tests/fixtures/sample_receipt_simple.png"
```

## Extractor backend switch

Default is Docling. To change:
```bash
EXTRACTOR_BACKEND=docling
```

## Notes
- First image extraction will download Docling OCR models (RapidOCR). This can take several minutes on first run.
- If you do not set a valid `LLM_API_KEY`, the worker uses a stub extraction and still completes the pipeline.
- R2 storage paths:
  - originals/<company_id>/<doc_id>/<filename>
  - extractions/<company_id>/<doc_id>/text.txt
  - extractions/<company_id>/<doc_id>/document.md
  - extractions/<company_id>/<doc_id>/tables.json
  - outputs/<company_id>/<doc_id>/extracted.json
  - outputs/<company_id>/<doc_id>/exports/<destination_id>/<payload_hash>.json
