from fastapi import FastAPI
from fastapi.responses import HTMLResponse
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text
from redis import Redis
from redis.exceptions import RedisError

from api.config import settings
from api.routers import documents, export, companies, exports, bol, pod, claims
from api.dependencies import get_db, get_storage

app = FastAPI(title="Receipt Autopilot API")

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.API_CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(documents.router, prefix="/api/v1")
app.include_router(bol.router, prefix="/api/v1")
app.include_router(pod.router, prefix="/api/v1")
app.include_router(claims.router, prefix="/api/v1")
app.include_router(export.router, prefix="/api/v1")
app.include_router(companies.router, prefix="/api/v1")
app.include_router(exports.router, prefix="/api/v1")


@app.get("/", response_class=HTMLResponse)
async def ui_home():
    return """
<!doctype html>
<html lang="en">
  <head>
    <meta charset="utf-8" />
    <meta name="viewport" content="width=device-width, initial-scale=1" />
    <title>Receipt Autopilot MVP</title>
    <link rel="stylesheet" href="https://unpkg.com/@picocss/pico@2/css/pico.min.css">
    <style>
      body { max-width: 900px; margin: 2rem auto; }
      .row { display: flex; gap: 1rem; align-items: center; flex-wrap: wrap; }
      .status { padding: 0.75rem; background: #f8f9fa; border-radius: 6px; }
      .links a { display: inline-block; margin-right: 0.5rem; }
    </style>
  </head>
  <body>
    <main>
      <h1>Receipt Autopilot MVP</h1>
      <p>Upload a document, track status, download artifacts, and trigger export.</p>

      <div class="row">
        <label>
          Company ID
          <input id="companyId" type="text" placeholder="company UUID" />
        </label>
        <label>
          File
          <input id="fileInput" type="file" />
        </label>
        <button id="uploadBtn">Upload</button>
      </div>

      <section class="status" id="statusBox">
        <strong>Status:</strong> <span id="statusText">idle</span><br />
        <strong>Doc ID:</strong> <span id="docIdText">-</span>
      </section>

      <section>
        <h3>Artifacts</h3>
        <div class="links" id="artifactLinks"></div>
      </section>

      <section>
        <h3>Export</h3>
        <div class="row">
          <button id="exportBtn" disabled>Trigger Export</button>
          <span id="exportStatus">-</span>
        </div>
      </section>

      <section>
        <h3>Google Sheets Setup</h3>
        <div class="row">
          <label>
            Spreadsheet ID
            <input id="gsSpreadsheetId" type="text" placeholder="spreadsheet ID" />
          </label>
          <label>
            Sheet Name
            <input id="gsSheetName" type="text" value="Sheet1" />
          </label>
          <label>
            Auto Export
            <input id="gsAutoExport" type="checkbox" checked />
          </label>
          <label>
            Schema Mode
            <select id="gsSchemaMode">
              <option value="add_missing" selected>Add Missing</option>
              <option value="safe">Safe (no changes)</option>
            </select>
          </label>
          <label>
            Extras Column
            <input id="gsExtrasColumn" type="text" value="extras_json" />
          </label>
          <label>
            Include Extras
            <input id="gsIncludeExtras" type="checkbox" checked />
          </label>
          <button id="gsSaveBtn">Save</button>
          <button id="gsTestBtn" disabled>Test Export</button>
        </div>
        <label>
          Aliases (JSON)
          <textarea id="gsAliases" rows="3">{ "merchant": "vendor_name", "tax": "vat_amount" }</textarea>
        </label>
        <div id="gsStatus">-</div>
      </section>
    </main>

    <script>
      const companyInput = document.getElementById('companyId');
      const fileInput = document.getElementById('fileInput');
      const uploadBtn = document.getElementById('uploadBtn');
      const statusText = document.getElementById('statusText');
      const docIdText = document.getElementById('docIdText');
      const artifactLinks = document.getElementById('artifactLinks');
      const exportBtn = document.getElementById('exportBtn');
      const exportStatus = document.getElementById('exportStatus');
      const gsSpreadsheetId = document.getElementById('gsSpreadsheetId');
      const gsSheetName = document.getElementById('gsSheetName');
      const gsAutoExport = document.getElementById('gsAutoExport');
      const gsSchemaMode = document.getElementById('gsSchemaMode');
      const gsExtrasColumn = document.getElementById('gsExtrasColumn');
      const gsIncludeExtras = document.getElementById('gsIncludeExtras');
      const gsAliases = document.getElementById('gsAliases');
      const gsSaveBtn = document.getElementById('gsSaveBtn');
      const gsTestBtn = document.getElementById('gsTestBtn');
      const gsStatus = document.getElementById('gsStatus');

      let currentDocId = null;

      async function loadDefaultCompany() {
        try {
          const res = await fetch('/api/v1/companies/default');
          if (!res.ok) return;
          const data = await res.json();
          if (data.company_id) {
            companyInput.value = data.company_id;
          }
        } catch (e) {}
      }

      async function uploadFile() {
        const file = fileInput.files[0];
        const companyId = companyInput.value.trim();
        if (!file || !companyId) {
          alert('File and Company ID are required.');
          return;
        }
        statusText.textContent = 'uploading...';
        const form = new FormData();
        form.append('file', file);
        const res = await fetch(`/api/v1/documents/upload?source=web`, {
          method: 'POST',
          headers: { 'X-Company-Id': companyId },
          body: form
        });
        const body = await res.text();
        if (!res.ok) {
          statusText.textContent = 'upload failed';
          alert(body);
          return;
        }
        const data = JSON.parse(body);
        currentDocId = data.id;
        docIdText.textContent = currentDocId;
        statusText.textContent = data.status || 'uploaded';
        exportBtn.disabled = false;
        gsTestBtn.disabled = false;
        pollStatus();
      }

      async function pollStatus() {
        if (!currentDocId) return;
        const companyId = companyInput.value.trim();
        const res = await fetch(`/api/v1/documents/${currentDocId}`, {
          headers: { 'X-Company-Id': companyId }
        });
        if (!res.ok) return;
        const data = await res.json();
        statusText.textContent = data.document?.status || 'unknown';
        if (['processed','needs_review','duplicate','failed'].includes(data.document?.status)) {
          await loadArtifacts();
        } else {
          setTimeout(pollStatus, 2000);
        }
      }

      async function loadArtifacts() {
        if (!currentDocId) return;
        const companyId = companyInput.value.trim();
        const res = await fetch(`/api/v1/documents/${currentDocId}/artifacts`, {
          headers: { 'X-Company-Id': companyId }
        });
        if (!res.ok) return;
        const data = await res.json();
        const art = data.artifacts || {};
        const entries = [
          ['original', art.original],
          ['extracted.json', art.extracted_json],
          ['text.txt', art.text],
          ['document.md', art.markdown],
          ['tables.json', art.tables],
        ];
        artifactLinks.innerHTML = '';
        for (const [label, url] of entries) {
          if (!url) continue;
          const a = document.createElement('a');
          a.href = url;
          a.textContent = label;
          a.target = '_blank';
          artifactLinks.appendChild(a);
        }
      }

      async function triggerExport() {
        if (!currentDocId) return;
        const companyId = companyInput.value.trim();
        exportStatus.textContent = 'queued';
        const res = await fetch(`/api/v1/documents/${currentDocId}/export`, {
          method: 'POST',
          headers: { 'X-Company-Id': companyId }
        });
        const body = await res.text();
        if (!res.ok) {
          exportStatus.textContent = 'failed';
          alert(body);
          return;
        }
        const data = JSON.parse(body);
        const exportRunId = data.export_run_id;
        if (!exportRunId) {
          exportStatus.textContent = data.status || 'queued';
          return;
        }
        pollExport(exportRunId);
      }

      async function pollExport(runId) {
        const companyId = companyInput.value.trim();
        const res = await fetch(`/api/v1/exports/${runId}`, {
          headers: { 'X-Company-Id': companyId }
        });
        if (!res.ok) return;
        const data = await res.json();
        exportStatus.textContent = data.status || 'unknown';
        if (data.last_error) {
          exportStatus.textContent = `${data.status}: ${data.last_error}`;
        }
        if (data.result_json && data.result_json.updatedRange) {
          exportStatus.textContent = `${data.status}: ${data.result_json.updatedRange}`;
        }
        if (!['success','failed','skipped'].includes(data.status)) {
          setTimeout(() => pollExport(runId), 2000);
        }
      }

      async function saveGoogleSheets() {
        const spreadsheetId = gsSpreadsheetId.value.trim();
        const sheetName = gsSheetName.value.trim() || 'Sheet1';
        const autoExport = gsAutoExport.checked;
        const schemaMode = gsSchemaMode.value;
        const extrasColumn = gsExtrasColumn.value.trim() || 'extras_json';
        const includeExtras = gsIncludeExtras.checked;
        let aliases = null;
        try {
          aliases = JSON.parse(gsAliases.value.trim() || '{}');
        } catch (e) {
          gsStatus.textContent = 'Invalid aliases JSON.';
          return;
        }
        if (!spreadsheetId) {
          alert('Spreadsheet ID is required.');
          return;
        }
        gsStatus.textContent = 'saving...';
        const res = await fetch('/api/v1/companies/default/destination/google_sheets', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            spreadsheet_id: spreadsheetId,
            sheet_name: sheetName,
            auto_export: autoExport,
            aliases: aliases,
            extras_column: extrasColumn,
            include_extras: includeExtras,
            schema_mode: schemaMode,
            freeze_header: true
          })
        });
        const body = await res.text();
        if (!res.ok) {
          gsStatus.textContent = 'failed';
          alert(body);
          return;
        }
        const data = JSON.parse(body);
        gsStatus.textContent = `saved (auto_export=${data.auto_export})`;
      }

      async function testGoogleSheetsExport() {
        if (!currentDocId) {
          alert('Upload a document first.');
          return;
        }
        await triggerExport();
      }

      uploadBtn.addEventListener('click', uploadFile);
      exportBtn.addEventListener('click', triggerExport);
      gsSaveBtn.addEventListener('click', saveGoogleSheets);
      gsTestBtn.addEventListener('click', testGoogleSheetsExport);
      loadDefaultCompany();
    </script>
  </body>
</html>
"""


@app.get("/health")
async def health_check():
    return {"status": "healthy"}


@app.get("/health/redis")
async def redis_health():
    try:
        redis_client = Redis.from_url(settings.REDIS_URL)
        redis_client.ping()
        return {"status": "healthy", "service": "redis"}
    except RedisError as e:
        return {"status": "unhealthy", "service": "redis", "error": str(e)}


@app.get("/health/db")
async def db_health():
    try:
        from db.engine import engine
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        return {"status": "healthy", "service": "database"}
    except Exception as e:
        return {"status": "unhealthy", "service": "database", "error": str(e)}
