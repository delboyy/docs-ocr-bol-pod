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

mask_secret() {
  local value="$1"
  local length=${#value}
  if [[ $length -le 6 ]]; then
    echo "***"
    return
  fi
  echo "${value:0:3}***${value: -2}"
}

if ! command -v docker >/dev/null 2>&1; then
  echo "docker is required"
  exit 1
fi

if ! docker info >/dev/null 2>&1; then
  echo "Docker daemon is not running."
  exit 1
fi

echo "---- Verify Env ----"
echo "STORAGE_BACKEND=${STORAGE_BACKEND:-}"
echo "S3_ENDPOINT_URL=${S3_ENDPOINT_URL:-}"
echo "S3_BUCKET=${S3_BUCKET:-}"
echo "S3_REGION=${S3_REGION:-auto}"
echo "S3_FORCE_PATH_STYLE=${S3_FORCE_PATH_STYLE:-true}"
echo "S3_ACCESS_KEY_ID=$(mask_secret "${S3_ACCESS_KEY_ID:-}")"
echo "S3_SECRET_ACCESS_KEY=$(mask_secret "${S3_SECRET_ACCESS_KEY:-}")"
echo "GOOGLE_SHEETS_SPREADSHEET_ID=${GOOGLE_SHEETS_SPREADSHEET_ID:-}"
echo "GOOGLE_SHEETS_SHEET_NAME=${GOOGLE_SHEETS_SHEET_NAME:-Sheet1}"
if [[ -n "${GOOGLE_SERVICE_ACCOUNT_JSON:-}" ]]; then
  echo "GOOGLE_SERVICE_ACCOUNT_JSON=present"
elif [[ -n "${GOOGLE_SERVICE_ACCOUNT_B64:-}" ]]; then
  echo "GOOGLE_SERVICE_ACCOUNT_B64=present"
else
  echo "GOOGLE_SERVICE_ACCOUNT_JSON="
  echo "GOOGLE_SERVICE_ACCOUNT_B64="
fi
SERVICE_EMAIL=$(python - <<'PY'
import os, json, base64
raw = os.environ.get("GOOGLE_SERVICE_ACCOUNT_JSON")
if not raw:
    b64 = os.environ.get("GOOGLE_SERVICE_ACCOUNT_B64")
    if b64:
        try:
            raw = base64.b64decode(b64).decode("utf-8")
        except Exception:
            raw = ""
email = ""
if raw:
    try:
        email = json.loads(raw).get("client_email", "")
    except Exception:
        email = ""
print(email)
PY
)
if [[ -n "$SERVICE_EMAIL" ]]; then
  echo "GOOGLE_SERVICE_ACCOUNT_EMAIL=$SERVICE_EMAIL"
fi
echo "--------------------"

echo "Bringing services up (no build)..."
docker compose up -d

echo "Applying migrations..."
docker compose exec -T api alembic upgrade head

set +e
SMOKE_SKIP_BUILD=1 ./scripts/smoke_test_e2e.sh
SMOKE_STATUS=$?

python scripts/parse_s3_events.py
PARSE_STATUS=$?
set -e

if [[ $SMOKE_STATUS -eq 0 && $PARSE_STATUS -eq 0 ]]; then
  echo "VERIFY PASS ✅"
  exit 0
fi

echo "VERIFY FAIL ❌"
echo "Smoke test exit code: $SMOKE_STATUS"
echo "Parse exit code: $PARSE_STATUS"
echo "Check logs:"
echo "  docker compose logs --tail=200 api"
echo "  docker compose logs --tail=200 worker"
exit 1
