# Agent Roles & Interlinked Workflow (Coding Agents)

## Core principle
One agent owns one “chunk” of the system. They collaborate through **shared docs + shared interfaces** (schemas, endpoints, tasks), not through vague conversation.

## Shared artifacts (the glue)
- `docs/PROJECT_OVERVIEW.md` (product truth)
- `docs/ARCHITECTURE_PIPELINE.md` (pipeline truth)
- `docs/DATA_SCHEMA.json` (schema truth)
- `docs/API_CONTRACT.md` (endpoint truth)
- `docs/CONFIDENCE_RULES.md` (validation truth)

## Recommended agents

### 1) Product / PRD Agent
Outputs:
- PRD (scope, personas, flows, success metrics)
- Edge cases list (cash receipts, split bills, credit notes)

### 2) Architecture Agent
Outputs:
- system diagram + component list
- DB schema (tables, indexes)
- task queue design

### 3) Backend API Agent (FastAPI)
Outputs:
- auth + multi-tenant routing
- upload endpoints
- document list/detail endpoints
- export endpoints (CSV / Sheets)

### 4) OCR & Parsing Agent
Outputs:
- PaddleOCR integration (PP-StructureV3 pipeline)
- Surya fallback
- standardized OCR output format
- benchmark script for sample docs

### 5) Extraction / LLM Agent
Outputs:
- extraction prompts (JSON-only)
- Pydantic schema enforcement + repair loop
- self-check prompts
- providers abstraction (hosted vs local)

### 6) WhatsApp Integration Agent
Outputs:
- WhatsApp Cloud API webhook handler
- media retrieval + download
- onboarding code linking users to companies
- rate-limit/backoff

### 7) Review UI Agent (Frontend)
Outputs:
- doc viewer + editable fields
- “flag reasons” UI
- approve/edit flows

### 8) QA / Test Agent
Outputs:
- test dataset + golden JSON outputs
- unit tests for VAT checks + dedupe
- integration tests for pipeline

### 9) DevOps / Deployment Agent
Outputs:
- Docker Compose (api, worker, redis, postgres)
- env var template
- logging + error reporting

## How agents interlink (the contracts)
- OCR Agent outputs standardized `ocr_payload` JSON → Extraction Agent consumes it.
- Extraction Agent outputs `extracted_fields` JSON + `confidence` + `flags` → Backend stores it.
- Backend exposes `/documents/{id}` → Frontend renders it.
- WhatsApp Agent only needs to hand Backend a stored file + metadata (source=whatsapp).
- QA Agent maintains “sample docs → expected outputs” to prevent regressions.

## Milestone plan (what each agent builds, in order)
M0 (Day 1–2): Product truth + schema truth
- PRD Agent + Architecture Agent finalize scope + JSON schema

M1 (Week 1): Web upload → OCR → extraction → CSV
- Backend + OCR + LLM + QA agents

M2 (Week 2): Review UI + confidence routing
- Frontend + Backend + QA

M3 (Week 3): WhatsApp intake
- WhatsApp Agent + Backend + QA

M4 (Week 4): Google Sheets + Drive evidence packs
- Backend Agent (integrations) + QA

Deliverable each milestone: working demo + tests + deployment notes.
