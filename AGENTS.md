# AGENTS.md

Repository: https://github.com/delboyy/docs-ocr

## Operating Rules
- Always run CodeRabbit CLI review for code changes (e.g., `coderabbit review --plain`) and apply findings or note why not.
- After any update, commit and push to the repo. If no commit message is provided, use a concise, descriptive one.
- Always read `PROJECTSTATUS.md` at the start of a task and update it after meaningful changes.
- New agents must read the relevant docs before working: at minimum `PROJECTSTATUS.md`, `RUNBOOK.md`, `README.md`, and `techstack.md` (plus any referenced docs that matter for the task).
- For pipeline changes, run `SMOKE_SKIP_BUILD=1 ./scripts/smoke_test_e2e.sh` and `python scripts/parse_s3_events.py` (or explain why not).
- For DB schema changes, run `docker compose exec -T api alembic upgrade head` and verify `alembic heads`.
- Keep API/worker boundary: API **must not** import worker code; only enqueue by task name.
- R2 (S3-compatible) is the default storage backend; do not add MinIO or PaddleOCR to the critical path.
- Update `RUNBOOK.md` whenever endpoints, env vars, or storage behavior change.
- For storage changes, ensure `S3_EVENT` logs and `S3_COUNTS` output stay accurate.
- Avoid Docker disk bloat: do not bake models into images; avoid `--no-cache` unless necessary; keep `.dockerignore` current; prefer runtime cache mounts; periodically prune stale build cache if disk grows.
