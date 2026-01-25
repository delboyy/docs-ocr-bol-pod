import hashlib
import json
import logging
import time
import uuid as uuid_module
from datetime import datetime, timezone
from typing import Any

from celery import shared_task

from db.engine import SessionLocal
from db.models import Document, ExtractionResult, ExportDestination, ExportRun, ExportTemplate
from storage import get_storage_client, storage_context
from worker.exports import (
    apply_mapping,
    send_webhook,
    WebhookExportError,
    send_google_sheets,
    GoogleSheetsExportError,
    preflight_google_sheets,
)
from sqlalchemy.orm.attributes import flag_modified

logger = logging.getLogger(__name__)


def _payload_hash(payload: dict) -> str:
    canonical = json.dumps(payload, sort_keys=True, ensure_ascii=True)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


@shared_task(
    bind=True,
    name="worker.tasks.export_document",
    max_retries=3,
    autoretry_for=(Exception,),
    retry_backoff=True,
    retry_backoff_max=300,
    retry_jitter=True,
)
def export_document(self, doc_id: str, force: bool = False, run_ids: list | None = None) -> dict:
    start_time = time.monotonic()
    with SessionLocal() as session:
        document = session.query(Document).filter(Document.id == uuid_module.UUID(doc_id)).first()
        if not document:
            return {"doc_id": doc_id, "status": "document_not_found"}

        extraction = (
            session.query(ExtractionResult)
            .filter(ExtractionResult.document_id == uuid_module.UUID(doc_id))
            .order_by(ExtractionResult.created_at.desc())
            .first()
        )
        if not extraction:
            return {"doc_id": doc_id, "status": "no_extraction"}

        destinations = (
            session.query(ExportDestination)
            .filter(ExportDestination.company_id == document.company_id, ExportDestination.enabled.is_(True))
            .all()
        )
        if not destinations:
            _update_export_timing(session, extraction, start_time)
            session.commit()
            return {"doc_id": doc_id, "status": "no_destinations"}

        storage_client = get_storage_client()
        r2_counters = {
            "r2_get_count": 0,
            "r2_put_count": 0,
            "r2_head_count": 0,
            "stage_cache_hit": 0,
            "stage_cache_miss": 0,
        }
        storage_ctx = storage_context(
            doc_id=str(document.id),
            company_id=str(document.company_id),
            counters=r2_counters,
        )
        storage_ctx.__enter__()
        results: list[dict[str, Any]] = []

        try:
            run_lookup = {}
            if run_ids:
                for item in run_ids:
                    run_id = item.get("run_id")
                    dest_id = item.get("destination_id")
                    if run_id and dest_id:
                        run_lookup[uuid_module.UUID(dest_id)] = uuid_module.UUID(run_id)

            if run_lookup:
                destinations = [dest for dest in destinations if dest.id in run_lookup]
                if not destinations:
                    _update_export_timing(session, extraction, start_time)
                    session.commit()
                    return {"doc_id": doc_id, "status": "no_matching_destinations"}

            for destination in destinations:
                template = None
                if destination.template_id:
                    template = session.query(ExportTemplate).filter(ExportTemplate.id == destination.template_id).first()

                mapping_json = template.mapping_json if template else {}
                payload = apply_mapping(extraction.extracted_json, mapping_json) if mapping_json else extraction.extracted_json
                payload_hash = _payload_hash(payload)

                existing_run = (
                    session.query(ExportRun)
                    .filter(
                        ExportRun.document_id == document.id,
                        ExportRun.destination_id == destination.id,
                    )
                    .order_by(ExportRun.created_at.desc())
                    .first()
                )

                run = None
                run_id = run_lookup.get(destination.id)
                if run_id:
                    run = session.query(ExportRun).filter(ExportRun.id == run_id).first()
                elif existing_run:
                    run = existing_run

                if run and run.status == "success" and not force:
                    results.append(
                        {
                            "destination_id": str(destination.id),
                            "status": "skipped",
                            "export_run_id": str(run.id),
                        }
                    )
                    continue

                payload_key = (
                    f"outputs/{document.company_id}/{document.id}/exports/{destination.id}/{payload_hash}.json"
                )
                storage_client.upload_file(
                    json.dumps(payload, ensure_ascii=True).encode("utf-8"),
                    payload_key,
                    content_type="application/json",
                )

                attempts = 0
                last_error = None
                status = "success"
                result_json = None

                try:
                    if destination.type == "webhook":
                        response = send_webhook(payload, destination.config_json)
                        attempts = response.get("attempts", 1)
                    elif destination.type == "google_sheets":
                        preflight_google_sheets(destination.config_json)
                        response = send_google_sheets(payload, destination.config_json)
                        attempts = 1
                        result_json = response
                    else:
                        raise ValueError(f"Unsupported export destination type: {destination.type}")
                except (WebhookExportError, GoogleSheetsExportError, Exception) as exc:
                    status = "failed"
                    last_error = str(exc)
                    if attempts == 0:
                        attempts = 1
                    logger.warning("Export failed doc_id=%s destination=%s error=%s", doc_id, destination.id, exc)

                if not run:
                    run = ExportRun(
                        document_id=document.id,
                        destination_id=destination.id,
                        status=status,
                        attempts=attempts,
                        last_error=last_error,
                        payload_hash=payload_hash,
                        payload_s3_key=payload_key,
                        result_json=result_json,
                        created_at=datetime.now(timezone.utc),
                    )
                    session.add(run)
                else:
                    run.status = status
                    run.attempts = attempts
                    run.last_error = last_error
                    run.payload_hash = payload_hash
                    run.payload_s3_key = payload_key
                    run.result_json = result_json
                if destination.type == "google_sheets" and isinstance(result_json, dict):
                    logger.info(
                        "SHEETS_APPEND mapped_headers=%s filled=%s extras_keys=%s updatedRange=%s",
                        result_json.get("mapped_headers"),
                        result_json.get("filled"),
                        result_json.get("extras_keys"),
                        result_json.get("updatedRange"),
                    )
                logger.info(
                    "AUTO_EXPORT_RESULT doc_id=%s destination_id=%s export_run_id=%s status=%s updatedRange=%s error=%s",
                    doc_id,
                    destination.id,
                    run.id,
                    status,
                    (result_json or {}).get("updatedRange") if isinstance(result_json, dict) else None,
                    last_error,
                )
                results.append(
                    {
                        "destination_id": str(destination.id),
                        "status": status,
                        "export_run_id": str(run.id),
                    }
                )
        finally:
            try:
                storage_ctx.__exit__(None, None, None)
            except Exception:
                pass

        _update_export_timing(session, extraction, start_time)
        doc_meta = document.meta or {}
        doc_meta.setdefault("r2", {})
        doc_meta["r2"]["get_count"] = doc_meta["r2"].get("get_count", 0) + r2_counters.get("r2_get_count", 0)
        doc_meta["r2"]["put_count"] = doc_meta["r2"].get("put_count", 0) + r2_counters.get("r2_put_count", 0)
        doc_meta["r2"]["head_count"] = doc_meta["r2"].get("head_count", 0) + r2_counters.get("r2_head_count", 0)
        doc_meta["r2"]["stage_cache_hit"] = doc_meta["r2"].get("stage_cache_hit", 0) + r2_counters.get("stage_cache_hit", 0)
        doc_meta["r2"]["stage_cache_miss"] = doc_meta["r2"].get("stage_cache_miss", 0) + r2_counters.get("stage_cache_miss", 0)
        document.meta = dict(doc_meta)
        flag_modified(document, "meta")

        logger.info(
            "S3_COUNTS_EXPORT doc_id=%s get=%s put=%s head=%s stage_hit=%s stage_miss=%s",
            doc_id,
            r2_counters.get("r2_get_count", 0),
            r2_counters.get("r2_put_count", 0),
            r2_counters.get("r2_head_count", 0),
            r2_counters.get("stage_cache_hit", 0),
            r2_counters.get("stage_cache_miss", 0),
        )
        session.commit()

    return {"doc_id": doc_id, "status": "completed", "results": results}


def _update_export_timing(session, extraction: ExtractionResult, start_time: float) -> None:
    export_ms = round((time.monotonic() - start_time) * 1000, 2)
    extracted_json = extraction.extracted_json or {}
    meta = extracted_json.get("_meta", {})
    timings = meta.get("timings", {})
    timings["export_ms"] = export_ms
    meta["timings"] = timings
    extracted_json["_meta"] = meta
    extraction.extracted_json = extracted_json
    session.add(extraction)
