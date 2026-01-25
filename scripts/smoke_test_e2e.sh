#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

if [[ -f ".env" ]]; then
  set -a
  # shellcheck disable=SC1091
  source ".env"
  set +a
fi

if [[ -f ".env.local" ]]; then
  set -a
  # shellcheck disable=SC1091
  source ".env.local"
  set +a
fi

if ! command -v docker >/dev/null 2>&1; then
  echo "docker is required"
  exit 1
fi

if ! command -v docker-compose >/dev/null 2>&1 && ! docker compose version >/dev/null 2>&1; then
  echo "docker compose is required"
  exit 1
fi

if [[ -z "${S3_ENDPOINT_URL:-}" && -n "${S3_ENDPOINT:-}" ]]; then
  export S3_ENDPOINT_URL="$S3_ENDPOINT"
fi
if [[ -z "${S3_ACCESS_KEY_ID:-}" && -n "${S3_ACCESS_KEY:-}" ]]; then
  export S3_ACCESS_KEY_ID="$S3_ACCESS_KEY"
fi
if [[ -z "${S3_SECRET_ACCESS_KEY:-}" && -n "${S3_SECRET_KEY:-}" ]]; then
  export S3_SECRET_ACCESS_KEY="$S3_SECRET_KEY"
fi

mask_secret() {
  local value="$1"
  local length=${#value}
  if [[ $length -le 6 ]]; then
    echo "***"
    return
  fi
  echo "${value:0:3}***${value: -2}"
}

echo "---- Smoke Test Env ----"
echo "STORAGE_BACKEND=${STORAGE_BACKEND:-}"
echo "S3_ENDPOINT_URL=${S3_ENDPOINT_URL:-}"
echo "S3_BUCKET=${S3_BUCKET:-}"
echo "S3_REGION=${S3_REGION:-auto}"
echo "S3_FORCE_PATH_STYLE=${S3_FORCE_PATH_STYLE:-true}"
echo "S3_ACCESS_KEY_ID=$(mask_secret "${S3_ACCESS_KEY_ID:-}")"
echo "S3_SECRET_ACCESS_KEY=$(mask_secret "${S3_SECRET_ACCESS_KEY:-}")"
if [[ -n "${GOOGLE_SERVICE_ACCOUNT_JSON:-}" ]]; then
  echo "GOOGLE_SERVICE_ACCOUNT_JSON=present"
else
  echo "GOOGLE_SERVICE_ACCOUNT_JSON="
fi
if [[ -n "${GOOGLE_SERVICE_ACCOUNT_B64:-}" ]]; then
  echo "GOOGLE_SERVICE_ACCOUNT_B64=present"
else
  echo "GOOGLE_SERVICE_ACCOUNT_B64="
fi
echo "GOOGLE_SHEETS_SPREADSHEET_ID=${GOOGLE_SHEETS_SPREADSHEET_ID:-}"
echo "GOOGLE_SHEETS_SHEET_NAME=${GOOGLE_SHEETS_SHEET_NAME:-Sheet1}"
echo "------------------------"

S3_REQUIRED=(S3_ENDPOINT_URL S3_BUCKET S3_ACCESS_KEY_ID S3_SECRET_ACCESS_KEY)
MISSING=()
for var in "${S3_REQUIRED[@]}"; do
  if [[ -z "${!var:-}" ]]; then
    MISSING+=("$var")
  fi
done

if [[ ${#MISSING[@]} -gt 0 ]]; then
  export STORAGE_BACKEND=local
  echo "R2 envs missing; using local storage fallback for smoke test."
  echo "Missing vars: ${MISSING[*]}"
else
  export STORAGE_BACKEND=s3
fi

export S3_REGION="${S3_REGION:-auto}"
export S3_FORCE_PATH_STYLE="${S3_FORCE_PATH_STYLE:-true}"

GSHEET_ENABLED=0
if [[ -n "${GOOGLE_SHEETS_SPREADSHEET_ID:-}" ]]; then
  if [[ -n "${GOOGLE_SERVICE_ACCOUNT_JSON:-}" || -n "${GOOGLE_SERVICE_ACCOUNT_B64:-}" ]]; then
    GSHEET_ENABLED=1
  fi
fi

if [[ -n "${GOOGLE_SHEETS_SPREADSHEET_ID:-}" && "${GSHEET_ENABLED}" == "0" ]]; then
  echo "Google Sheets spreadsheet configured but service account credentials are missing."
  echo "Set GOOGLE_SERVICE_ACCOUNT_JSON or GOOGLE_SERVICE_ACCOUNT_B64."
  exit 1
fi

WEBHOOK_PORT="${WEBHOOK_PORT:-9001}"
WEBHOOK_LOG="${WEBHOOK_LOG:-/tmp/webhook_smoke.log}"

if [[ -n "${WEBHOOK_URL:-}" ]]; then
  WEBHOOK_URL="$WEBHOOK_URL"
else
  if [[ "$(uname -s)" == "Linux" ]]; then
    HOST_IP="${HOST_IP:-172.17.0.1}"
    WEBHOOK_URL="http://${HOST_IP}:${WEBHOOK_PORT}"
  else
    WEBHOOK_URL="http://host.docker.internal:${WEBHOOK_PORT}"
  fi
fi

python -u - <<PY >"$WEBHOOK_LOG" 2>&1 &
from http.server import BaseHTTPRequestHandler, HTTPServer

class Handler(BaseHTTPRequestHandler):
    def do_POST(self):
        length = int(self.headers.get('Content-Length', 0))
        body = self.rfile.read(length).decode('utf-8')
        print("--- Webhook Received ---")
        print(body)
        self.send_response(200)
        self.end_headers()

HTTPServer(('0.0.0.0', int("$WEBHOOK_PORT")), Handler).serve_forever()
PY
WEBHOOK_PID=$!

cleanup() {
  kill "$WEBHOOK_PID" >/dev/null 2>&1 || true
  if [[ -n "${TMP_UPLOAD:-}" && -f "$TMP_UPLOAD" ]]; then
    rm -f "$TMP_UPLOAD"
  fi
}
trap cleanup EXIT

# Ensure stack is up (include worker)
services_up() {
  local running
  running=$(docker compose ps --services --filter "status=running" | tr '\n' ' ')
  [[ "$running" == *"api"* && "$running" == *"worker"* && "$running" == *"postgres"* && "$running" == *"redis"* ]]
}

if [[ "${SMOKE_SKIP_UP:-}" == "1" ]]; then
  if ! services_up; then
    echo "SMOKE_SKIP_UP=1 but services are not all running. Start the stack first."
    exit 1
  fi
  echo "Skipping docker compose up (SMOKE_SKIP_UP=1)."
else
  if services_up; then
    echo "Services already running; skipping docker compose up."
  else
    if [[ "${SMOKE_SKIP_BUILD:-}" == "1" ]]; then
      docker compose up -d postgres redis api worker
    else
      docker compose up -d --build postgres redis api worker
    fi
  fi
fi

echo "Waiting for API..."
for i in {1..30}; do
  if curl -fsS http://localhost:8000/health >/dev/null 2>&1; then
    break
  fi
  sleep 2
done

if ! docker compose ps --services --filter "status=running" | grep -q "^worker$"; then
  echo "Worker is not running. Recent worker logs:"
  docker compose logs --tail=200 worker
  exit 1
fi

# Apply migrations

docker compose exec -T api alembic upgrade head

# Verify export tables exist
tables_check=$(docker compose exec -T postgres psql -U postgres -d receipt_autopilot -t -A -c \
  "select to_regclass('public.export_templates') is not null as has_templates, to_regclass('public.export_destinations') is not null as has_destinations;")
tables_check=$(echo "$tables_check" | tr -d '[:space:]')
if [[ "$tables_check" != "t|t" ]]; then
  echo "Required export tables missing: export_templates/export_destinations"
  exit 1
fi

COMPANY_ID=$(python - <<'PY'
import uuid
print(uuid.uuid4())
PY
)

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

if [[ "$GSHEET_ENABLED" == "1" ]]; then
  SHEET_NAME="${GOOGLE_SHEETS_SHEET_NAME:-Sheet1}"
  docker compose exec -T postgres psql -U postgres -d receipt_autopilot <<SQL
insert into companies (id, name, created_at)
values ('$COMPANY_ID', 'Smoke Test Co', now());

insert into export_destinations (id, company_id, type, enabled, auto_export, config_json, template_id, created_at)
values (
  '$DEST_ID',
  '$COMPANY_ID',
  'google_sheets',
  true,
  true,
   '{
      "spreadsheet_id": "${GOOGLE_SHEETS_SPREADSHEET_ID}",
      "sheet_name": "${SHEET_NAME}",
      "create_header_if_missing": true,
      "schema_mode": "add_missing",
      "freeze_header": true,
      "headers": ["doc_id","vendor_name","invoice_number","date","subtotal","vat_amount","total","currency","doc_type","source","extras_json"],
      "columns": ["doc_id","vendor_name","invoice_number","date","subtotal","vat_amount","total","currency","doc_type","source"],
      "aliases": {"merchant":"vendor_name","tax":"vat_amount"},
      "extras_column": "extras_json",
      "include_extras": true
    }',
  null,
  now()
);
SQL
else
  docker compose exec -T postgres psql -U postgres -d receipt_autopilot <<SQL
insert into companies (id, name, created_at)
values ('$COMPANY_ID', 'Smoke Test Co', now());

insert into export_templates (id, company_id, name, mapping_json, schema_version, created_at)
values (
  '$TEMPLATE_ID',
  '$COMPANY_ID',
  'Webhook v1',
  '{"fields": {"document_id": {"path": "doc_id"}, "total": {"path": "total", "round": 2}, "date": {"path": "date", "date_format": "%Y-%m-%d"}}}',
  'v1',
  now()
);

insert into export_destinations (id, company_id, type, enabled, auto_export, config_json, template_id, created_at)
values (
  '$DEST_ID',
  '$COMPANY_ID',
  'webhook',
  true,
  false,
  '{"url": "$WEBHOOK_URL"}',
  '$TEMPLATE_ID',
  now()
);
SQL
fi

TMP_UPLOAD=$(mktemp /tmp/receipt_smoke_XXXXXX)
cp tests/fixtures/sample_receipt_simple.png "$TMP_UPLOAD"
python - <<PY
import os
with open("$TMP_UPLOAD", "ab") as f:
    f.write(os.urandom(16))
PY

UPLOAD_RESP=$(curl -sS --retry 3 --retry-delay 1 --retry-connrefused -w "\nHTTP_STATUS:%{http_code}\n" -X POST "http://localhost:8000/api/v1/documents/upload?source=web" \
  -H "X-Company-Id: $COMPANY_ID" \
  -F "file=@$TMP_UPLOAD")

HTTP_LINE=$(printf "%s" "$UPLOAD_RESP" | tail -n 1)
HTTP_CODE="${HTTP_LINE#HTTP_STATUS:}"
BODY=$(printf "%s" "$UPLOAD_RESP" | sed '$d')

if [[ -z "$BODY" || "$HTTP_CODE" != "201" && "$HTTP_CODE" != "200" ]]; then
  echo "Upload failed. HTTP $HTTP_CODE"
  echo "Response body:"
  echo "$BODY"
  echo "Recent API logs:"
  docker compose logs --tail=200 api
  exit 1
fi

DOC_ID=$(python - <<PY
import json
import sys
body = '''$BODY'''
try:
    data = json.loads(body)
except Exception as exc:
    sys.stderr.write(f"Invalid JSON response: {exc}\\n")
    sys.stderr.write(body + "\\n")
    raise SystemExit(1)
print(data.get("id", ""))
PY
)

if [[ -z "$DOC_ID" ]]; then
  echo "Upload response missing doc_id"
  echo "$BODY"
  exit 1
fi

echo "Uploaded doc_id=$DOC_ID"

status=""
for i in {1..90}; do
  status=$(docker compose exec -T postgres psql -U postgres -d receipt_autopilot -t -A \
    -c "select status from documents where id='$DOC_ID'")
  status=$(echo "$status" | tr -d '[:space:]')
  if [[ "$status" == "processed" || "$status" == "needs_review" || "$status" == "duplicate" || "$status" == "failed" ]]; then
    break
  fi
  sleep 2
done

if [[ -z "$status" ]]; then
  echo "No status found for document"
  exit 1
fi

echo "Document status=$status"

if [[ "$status" != "processed" && "$status" != "needs_review" && "$status" != "duplicate" && "$status" != "failed" ]]; then
  echo "Document did not reach terminal status in time: $status"
  docker compose logs --tail=200 worker
  exit 1
fi

export_status=""
if [[ "$status" == "processed" ]]; then
  if [[ "$GSHEET_ENABLED" == "0" ]]; then
    curl -sS -X POST "http://localhost:8000/api/v1/documents/$DOC_ID/export" \
      -H "X-Company-Id: $COMPANY_ID" >/dev/null
  fi
  export_status=$(docker compose exec -T postgres psql -U postgres -d receipt_autopilot -t -A \
    -c "select status from export_runs where document_id='$DOC_ID' order by created_at desc limit 1")
  export_status=$(echo "$export_status" | tr -d '[:space:]')
fi

if [[ -z "$export_status" ]]; then
  if [[ "$status" == "processed" ]]; then
    for i in {1..30}; do
      export_status=$(docker compose exec -T postgres psql -U postgres -d receipt_autopilot -t -A \
        -c "select status from export_runs where document_id='$DOC_ID' order by created_at desc limit 1")
      export_status=$(echo "$export_status" | tr -d '[:space:]')
      if [[ -n "$export_status" ]]; then
        break
      fi
      sleep 2
    done
  fi
fi

if [[ "$status" == "processed" ]]; then
  if [[ "$export_status" != "success" && "$export_status" != "skipped" && "$export_status" != "failed" ]]; then
    for i in {1..30}; do
      export_status=$(docker compose exec -T postgres psql -U postgres -d receipt_autopilot -t -A \
        -c "select status from export_runs where document_id='$DOC_ID' order by created_at desc limit 1")
      export_status=$(echo "$export_status" | tr -d '[:space:]')
      if [[ "$export_status" == "success" || "$export_status" == "skipped" || "$export_status" == "failed" ]]; then
        break
      fi
      sleep 2
    done
  fi
  if [[ "$export_status" != "success" && "$export_status" != "skipped" ]]; then
    echo "Export run not successful: $export_status"
    exit 1
  fi

  echo "Export status=$export_status"
elif [[ "$status" == "failed" ]]; then
  echo "Document failed; check worker logs for error."
  docker compose logs --tail=200 worker
  exit 1
fi

if [[ "$status" == "processed" && "$GSHEET_ENABLED" == "1" ]]; then
  result_json=$(docker compose exec -T postgres psql -U postgres -d receipt_autopilot -t -A \
    -c "select coalesce(result_json::text, '{}') from export_runs r join export_destinations d on r.destination_id=d.id where r.document_id='$DOC_ID' and d.type='google_sheets' order by r.created_at desc limit 1")
  python - <<PY
import json
payload = '''$result_json'''
data = json.loads(payload) if payload.strip() else {}
if not data.get("updatedRange"):
    raise SystemExit("Google Sheets export missing updatedRange (row not appended?)")
if "extras_keys" not in data:
    raise SystemExit("Google Sheets export missing extras_keys (alias/extras mapping not applied)")
if data.get("extras_keys", 0) < 0:
    raise SystemExit("Google Sheets export extras_keys is invalid")
print("Google Sheets export result:", data)
PY

  docker compose exec -T worker python - <<PY
import os, base64, json, re
from google.oauth2 import service_account
from googleapiclient.discovery import build

spreadsheet_id = "${GOOGLE_SHEETS_SPREADSHEET_ID}"
sheet_name = "${GOOGLE_SHEETS_SHEET_NAME:-Sheet1}"

raw = os.environ.get("GOOGLE_SERVICE_ACCOUNT_JSON")
if not raw:
    b64 = os.environ.get("GOOGLE_SERVICE_ACCOUNT_B64", "")
    raw = base64.b64decode(b64).decode("utf-8")
info = json.loads(raw)
creds = service_account.Credentials.from_service_account_info(
    info, scopes=["https://www.googleapis.com/auth/spreadsheets.readonly"]
)
service = build("sheets", "v4", credentials=creds, cache_discovery=False)

def norm(val):
    cleaned = re.sub(r"\\s+", " ", val or "").strip().lower()
    cleaned = cleaned.replace(" ", "_")
    cleaned = re.sub(r"[^a-z0-9_]", "", cleaned)
    cleaned = re.sub(r"_+", "_", cleaned)
    return cleaned

resp = service.spreadsheets().values().get(
    spreadsheetId=spreadsheet_id,
    range=f"{sheet_name}!1:1",
).execute()
headers = resp.get("values", [])
row = headers[0] if headers else []
normalized = {norm(h) for h in row}
required = {"doc_id", "source", "extras_json"}
missing = sorted(required - normalized)
print("Sheet headers:", row)
if missing:
    raise SystemExit(f"Missing required headers after export: {missing}")
PY
fi

meta_json=$(docker compose exec -T postgres psql -U postgres -d receipt_autopilot -t -A \
  -c "select coalesce(meta::text, '{}') from documents where id='$DOC_ID'")

python - <<PY
import json
meta = json.loads('''$meta_json''') if '''$meta_json'''.strip() else {}
r2 = meta.get('r2', {})
print("R2 counts:", r2)
get_count = int(r2.get('get_count', 0))
if "${STORAGE_BACKEND:-}" == "s3":
    if get_count > 1:
        raise SystemExit(f"FAIL: r2_get_count > 1 ({get_count})")
PY

ARTIFACTS_RESP=$(curl -sS -w "\nHTTP_STATUS:%{http_code}\n" \
  -H "X-Company-Id: $COMPANY_ID" \
  "http://localhost:8000/api/v1/documents/$DOC_ID/artifacts")
ART_HTTP=$(printf "%s" "$ARTIFACTS_RESP" | tail -n 1 | sed 's/HTTP_STATUS://')
ART_BODY=$(printf "%s" "$ARTIFACTS_RESP" | sed '$d')

if [[ "$ART_HTTP" != "200" ]]; then
  echo "Artifacts endpoint failed HTTP $ART_HTTP"
  echo "$ART_BODY"
  exit 1
fi

python - <<PY
import json
body = '''$ART_BODY'''
data = json.loads(body)
art = data.get("artifacts", {})
required = ["original", "extracted_json"]
missing = [k for k in required if not art.get(k)]
if missing:
    raise SystemExit(f"Missing artifacts: {missing}")
print("Artifacts OK:", {k: bool(art.get(k)) for k in art})
PY

echo "Webhook log tail:" 
tail -n 10 "$WEBHOOK_LOG" || true
