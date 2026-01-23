# Locked Tech Stack — Local Dev + VPS Production (Receipt Autopilot)

This doc locks in the **exact** stack we’re using so agents don’t freestyle.  
Goal: **run locally first**, then lift-and-shift to VPS with minimal changes.

---

## 1) Local Dev Stack (Laptop)

### Purpose
Cold-run the full pipeline locally:
**upload → store → process_document → OCR → LLM extract → validate/confidence → export CSV**

### Locked components
- **Backend API:** FastAPI (Python **3.11**)
- **Workers:** Celery
- **Queue/Broker:** Redis (**Docker**)
- **Database:** Postgres (**Docker**)
- **Object Storage:** **MinIO** (**Docker**, S3-compatible)
- **Storage client:** S3-compatible client pointing at MinIO endpoint

### Why MinIO locally
MinIO speaks the **S3 API**, so your app code uses the same interface in dev + production (R2/S3).  
That avoids rewriting storage later.

### Local run model
- Use `docker-compose` to run: **postgres + redis + minio**
- Run API + worker either:
  - **inside Docker** (most reproducible), or
  - **locally in a Python venv** (fast iteration)

> Recommendation: start with “everything in docker” until stable, then move API/worker local if you want faster dev.

---

## 2) VPS / Production Stack (After Local is Stable)

### Purpose
Deploy a reliable MVP for first paying clients with minimal ops.

### Locked components
- **Hosting:** 1 VPS (Hetzner / DigitalOcean / etc.)
- **Runtime:** Docker Compose
- **Backend API:** FastAPI (Python **3.11**) in Docker
- **Workers:** Celery in Docker
- **Queue/Broker:** Redis in Docker (or managed later)
- **Database:** **Managed Postgres** (Supabase or Neon recommended)
- **Object Storage:** **Cloudflare R2** (S3-compatible)
- **Reverse proxy + TLS:** Caddy (or Nginx)

### Why R2 in production
- S3-compatible API (easy swap from MinIO/S3)
- Cost-effective for object storage
- Good fit when workers download lots of files for OCR

---

## 3) Authentication (Clerk) — Where It Fits

### Important clarification
**Clerk is authentication/user management — NOT a database.**

Use Clerk when you need:
- real user login
- orgs / multi-tenant accounts
- roles & permissions
- invite flows

### When to add Clerk
- After Milestone 1 is stable and tested end-to-end
- When you onboard real companies and need “proper accounts”

### Alternative
If you want fewer vendors, you can use **Supabase Auth** instead (DB + auth together).

---

## 4) Environment Variables (Single Interface for Dev + Prod)

The app must only rely on env vars so switching environments is just config.

### Storage env vars (S3-compatible; used by MinIO locally and R2 in prod)
- `S3_ENDPOINT`
- `S3_ACCESS_KEY`
- `S3_SECRET_KEY`
- `S3_BUCKET`
- `S3_REGION` (for R2 often `"auto"`, for MinIO `"us-east-1"`)
- `S3_USE_SSL` (`true/false`)

### Database
- `DATABASE_URL` (Postgres connection string)

### Redis
- `REDIS_URL`

### App
- `ENV=local|prod`
- `LOG_LEVEL=info|debug`
- `SECRET_KEY=...` (API secrets)

### LLM (choose provider later, but keep interface stable)
- `LLM_PROVIDER=hosted|local`
- `LLM_API_KEY=...` (if hosted)
- `LLM_BASE_URL=...` (if local or custom gateway)
- `LLM_MODEL=...`

---

## 5) Local Configuration (MinIO)

### Local endpoints
- `S3_ENDPOINT=http://localhost:9000`
- `S3_BUCKET=receipts`
- `S3_ACCESS_KEY=minioadmin` (or your value)
- `S3_SECRET_KEY=minioadmin` (or your value)
- `S3_REGION=us-east-1`
- `S3_USE_SSL=false`

### Local services (docker-compose)
- Postgres
- Redis
- MinIO (+ MinIO console)

---

## 6) Production Configuration (Cloudflare R2 + Managed Postgres)

### R2 endpoint pattern
- `S3_ENDPOINT=https://<accountid>.r2.cloudflarestorage.com`
- `S3_REGION=auto` (common for R2 S3 API usage)
- `S3_USE_SSL=true`
- Credentials come from Cloudflare R2 API keys

### Managed Postgres
- Use Supabase or Neon connection string for `DATABASE_URL`

---

## 7) Locked MVP Rule Set (to avoid scope creep)

### MVP includes
- Web upload intake
- Email intake (optional early)
- Storage to MinIO/R2
- Dedupe (sha256 + pHash)
- OCR (PaddleOCR primary, Surya fallback optional)
- LLM extraction to strict JSON schema
- Validation + confidence scoring
- Review UI (Milestone 2)
- CSV export (Milestone 1)
- Google Sheets / Drive exports (later)

### MVP excludes
- WhatsApp onboarding (handled separately)
- Full accounting integrations (QBO/Xero)
- Full line-item extraction everywhere
- Enterprise “one WA number per company” setup

---

## 8) Official Links (Docs)

```txt
Cloudflare R2: https://developers.cloudflare.com/r2/
Cloudflare R2 S3 API: https://developers.cloudflare.com/r2/api/s3/

MinIO: https://min.io/
MinIO GitHub: https://github.com/minio/minio

Supabase Docs: https://supabase.com/docs
Supabase Postgres: https://supabase.com/features/postgres-database
Supabase Auth: https://supabase.com/docs/guides/auth

Neon Postgres: https://neon.tech/docs

Clerk Docs: https://clerk.com/docs