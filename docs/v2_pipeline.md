# v2_pipeline.md — Receipt Autopilot (Docling + R2) | V2 Plan

This is the **next-step plan** from the current working MVP (Docling extraction + Cloudflare R2 storage + export framework + MVP HTML upload UI).

---

## 0) Where we are right now (V1 working baseline)

### Working components
- **API**: upload endpoint + status polling + artifact links (presigned URLs) + export trigger + export run polling.
- **Worker**: Docling-first extraction, creates artifacts, uploads to **Cloudflare R2**, writes extracted.json, and records **S3 GET/PUT/HEAD counters** (single-download proven).
- **DB**: Postgres with migrations **001–004** + export tables created and working.
- **Exports**: Webhook export works. Google Sheets exporter is currently a stub (or non-final).

### MVP UI
- A simple HTML page at `/` to:
  - Upload a file
  - Poll document status
  - Show artifact links (original + extracted.json + others)
  - Trigger export and poll export status

---

## 1) V2 Goal (the real value): “Always append rows to a Sheet”
Your concern is correct: a *one-off export per document* is not the end product.
V2 should behave like this:

1) User uploads receipt / invoice / POD
2) OCR + extraction runs
3) LLM converts to a stable schema (your columns)
4) **System automatically appends a new row to a target Google Sheet** (or other destination)
5) User can still download artifacts, but the “main output” is the spreadsheet being updated

---

## 2) V2: Data Model Decisions

### 2.1 Canonical “Receipt Row” schema (DB + exports)
Define a single normalized structure (example fields):
- `vendor_name`
- `date`
- `total`
- `currency`
- `tax_amount`
- `invoice_number`
- `payment_method`
- `category`
- `notes`
- `source_doc_id`
- `confidence_scores` (optional)

**Why:** If you don’t define this, every exporter becomes spaghetti.

### 2.2 DB storage policy
- **DB stores**:
  - Document metadata/status
  - Extracted structured fields (canonical schema)
  - Export runs + results
  - Per-document counters + timings
- **R2 stores**:
  - Original file
  - extracted.json + intermediate artifacts (text.md, tables.json, etc.)

---

## 3) V2: Export Architecture (simple + scalable)

### 3.1 Keep “Destination” as a first-class object
For each company:
- `export_destination` record:
  - type: `webhook`, `google_sheets`, `email`, etc.
  - config_json: e.g. sheet_id, tab_name, header mapping, etc.
  - enabled: true/false
- `export_template`:
  - mapping_json from canonical schema → destination columns

### 3.2 Auto-export rule
- After a document is marked `processed`:
  - If company has an enabled destination with `auto_export=true`:
    - create an `export_run`
    - enqueue worker export task
- UI “Export Now” stays as manual override.

---

## 4) V2: Google Sheets Export (recommended approach)

There are 2 ways. Pick based on who “owns” the Sheet.

### Option A (fastest + most reliable for MVP): **Service Account**
- You create a Google Cloud project + Service Account.
- You **share the target Google Sheet** with the service account email.
- Your app writes rows via Sheets API.

**Pros**
- Very stable.
- No user OAuth flows.
- Great for SMEs who just want it working.

**Cons**
- It’s *your* Google project, so you need to manage quotas, access, and trust.
- For some orgs, sharing sheets to external service accounts is blocked.

### Option B (harder but “proper SaaS”): OAuth per customer
- Each company authorizes their own Google account.
- You store refresh tokens securely.
- You write to sheets “as them”.

**Pros**
- Cleaner ownership and permissions.
- Works in environments where service account sharing is disallowed.

**Cons (this is why it’s “fiddly”)**
- OAuth consent screen + verification issues
- Token refresh edge cases
- Scopes and security reviews
- Users often pick the wrong Google account / wrong Drive
- Shared Drives / domain policies can break things

**Recommendation for you:** **Start with Option A**, then add Option B later.

---

## 5) V2 Build Steps (in order)

### Step 1 — Lock the canonical row output (highest leverage)
- Add `structured_fields` (canonical schema) to DB as JSON or explicit columns.
- Ensure worker always outputs it (even if some fields are null).
- Add basic validation + “confidence”.

### Step 2 — Implement Google Sheets exporter (Service Account)
- Add destination type `google_sheets`.
- Config:
  - `spreadsheet_id`
  - `sheet_name`
  - `append_mode`: `append_row`
  - `create_header_if_missing`: true/false
- Export logic:
  - Ensure header row exists (optional)
  - Append values in correct order
  - Return row index / updatedRange

### Step 3 — Make export automatic
- After process completes, create export_run + enqueue export task automatically (if enabled).
- Keep manual trigger.

### Step 4 — UI: Setup screen
- In the HTML UI, add:
  - Destination setup form (sheet ID, tab name)
  - “Test export” button
  - Toggle auto-export on/off
- This turns MVP into a sellable demo.

### Step 5 — Add idempotency protections
You **must** prevent duplicate rows if:
- task retries
- webhook retries
- user uploads same doc
- race conditions

Approach:
- export_run unique on (doc_id, destination_id)
- store `exported_row_id` / `updatedRange`
- worker checks if already exported

### Step 6 — Improve extraction quality (after exports are stable)
- tighten prompt
- add few-shot examples
- add VAT validation rules
- add vendor normalization

### Step 7 — WhatsApp upload wedge (later)
- WhatsApp inbound → upload API
- Keep the pipeline the same (just new ingestion channel)

---

## 6) Do you need n8n or Zapier?

No, you don’t *need* them for V2.

### When you should NOT use them (your case, early MVP)
- You want reliability + predictable costs.
- You want one tight workflow (upload → row appended).
- You don’t want users setting up messy automations.

### When you SHOULD use them (later)
- “Long tail” integrations (Notion, Airtable, HubSpot, Slack).
- Let clients self-serve without you writing a custom exporter every time.
- Use **webhook export** as the bridge: your app POSTs clean JSON → Zapier/n8n handles the rest.

**Best move:** native exporter for Google Sheets + webhook exporter for everything else.

---

## 7) Hosting / Deployment (minimal ops path)

### Storage
- Keep **Cloudflare R2** as object store (already working).

### API + Worker
- Start with a single VM or container host (cheap and simple):
  - API + Worker + Redis + Postgres (or managed Postgres)
- When you have paying customers:
  - Move Postgres to managed
  - Move redis to managed (optional)
  - Keep worker horizontally scalable

---

## 8) What to build next (exact next milestone)
**Milestone: “Upload → Process → Auto-append to Google Sheet”**
- One company
- One destination
- One sheet
- One row per doc
- Idempotent

That’s your first real demo.

