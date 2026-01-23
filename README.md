# Receipt Autopilot - UAE Receipt/Invoice Intake System

A Docker-based OCR and LLM-powered system for processing UAE receipts and invoices using PaddleOCR and OpenAI/Anthropic models.

## Prerequisites

- Docker and Docker Compose
- Cloudflare R2 or AWS S3 account for object storage
- OpenAI API key (or Anthropic API key)
- Requirements files:
  - `requirements-api.txt` (API container)
  - `requirements-worker.txt` (worker container)
  - `requirements-all.txt` (backup)

## Quick Start

1. Copy environment configuration:
   ```bash
   cp .env.example .env
   ```

2. Edit `.env` with your actual values:
   - Update `DATABASE_URL` with your PostgreSQL credentials
   - Update `REDIS_URL` if needed
   - Set your storage credentials (STORAGE_ENDPOINT, STORAGE_ACCESS_KEY_ID, etc.)
   - Set your LLM API key (LLM_API_KEY)

3. Start all services:
   ```bash
   make up
   ```

4. Run database migrations:
   ```bash
   make migrate
   ```

## Usage

### Upload a receipt/invoice
```bash
curl -X POST "http://localhost:8000/api/v1/documents/upload" \
  -F "file=@receipt.jpg" \
  -H "Authorization: Bearer your-token"
```

### List documents
```bash
curl "http://localhost:8000/api/v1/documents" \
  -H "Authorization: Bearer your-token"
```

### Export documents
```bash
curl "http://localhost:8000/api/v1/export/csv" \
  -H "Authorization: Bearer your-token" \
  -o export.csv
```

## Makefile Commands

- `make up` - Start all services in detached mode
- `make down` - Stop all services
- `make logs` - Follow worker logs
- `make migrate` - Run database migrations
- `make test` - Run tests
- `make shell-api` - Open shell in API container
- `make shell-worker` - Open shell in worker container

## Health Checks

- API health: `http://localhost:8000/health`
- Redis health: `http://localhost:8000/health/redis`
- Database health: `http://localhost:8000/health/db`

## Troubleshooting

### Services won't start
- Check logs: `docker-compose logs`
- Verify `.env` file exists and has correct values
- Ensure no port conflicts (8000, 5432, 6379)

### Database connection issues
- Ensure postgres service is running: `docker-compose ps postgres`
- Check DATABASE_URL format in `.env`

### Worker not processing tasks
- Check worker logs: `make logs`
- Verify Redis is accessible: `docker-compose exec api python -c "import redis; r = redis.from_url('redis://redis:6379/0'); print(r.ping())"`
- Check Celery broker connection in logs

### OCR not working
- Ensure PaddlePaddle installed correctly in worker container
- Check for required system dependencies in Dockerfile.worker
- Verify image format is supported (JPG, PNG, PDF)
