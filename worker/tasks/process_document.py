import json
import logging
import os
import time
import uuid as uuid_module
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from celery import shared_task
from worker.celery_app import celery_app
from db.engine import SessionLocal
from db.models import Document, ExtractionResult, AuditLog, DocumentStatus, ExportDestination, ExportRun
from worker.config import settings
from storage import get_storage_client, storage_context


logger = logging.getLogger(__name__)


@shared_task(
    bind=True,
    name="worker.tasks.process_document",
    max_retries=3,
    autoretry_for=(Exception,),
    retry_backoff=True,
    retry_backoff_max=300,
    retry_jitter=True,
)
def process_document(self, doc_id: str, file_path: str):
    from worker.tasks.dedupe import _dedupe_document
    from worker.tasks.ocr import ocr_document
    from worker.tasks.extract import llm_extract
    from worker.tasks.validate import validate_and_score

    with SessionLocal() as session:
        local_path = None
        storage_ctx = None
        try:
            doc = session.query(Document).filter(Document.id == uuid_module.UUID(doc_id)).first()
            if not doc:
                logger.error(f"Document {doc_id} not found")
                return {"error": "Document not found", "doc_id": doc_id}

            flags = []

            def create_audit_log(event_type: str, event_data: Optional[dict] = None):
                audit_log = AuditLog(
                    doc_id=uuid_module.UUID(doc_id),
                    event_type=event_type,
                    event_data=event_data or {},
                    created_at=datetime.now(timezone.utc),
                )
                session.add(audit_log)
                session.flush()

            def update_document_status(status: DocumentStatus):
                doc.status = status.value
                doc.updated_at = datetime.now(timezone.utc)
                session.flush()

            create_audit_log("pipeline_started", {"file_path": file_path})
            logger.info("process_document started doc_id=%s", doc_id)

            update_document_status(DocumentStatus.PROCESSING)

            storage_client = get_storage_client()
            r2_counters = {
                "r2_get_count": 0,
                "r2_put_count": 0,
                "r2_head_count": 0,
                "stage_cache_hit": 0,
                "stage_cache_miss": 0,
            }
            storage_ctx = storage_context(doc_id=str(doc.id), company_id=str(doc.company_id), counters=r2_counters)
            storage_ctx.__enter__()

            s3_get_ms = 0.0
            if settings.STORAGE_BACKEND.lower() == "local":
                local_path = os.path.join(settings.STORAGE_LOCAL_PATH, file_path.lstrip("/"))
            else:
                suffix = Path(doc.original_filename).suffix or Path(file_path).suffix
                os.makedirs("/tmp/docs-ocr", exist_ok=True)
                local_path = f"/tmp/docs-ocr/{doc_id}{suffix}"
                start_get = time.monotonic()
                storage_client.stage_to_local(file_path, local_path)
                s3_get_ms = (time.monotonic() - start_get) * 1000

            create_audit_log("status_change", {"status": "deduping"})
            logger.info("process_document dedupe doc_id=%s", doc_id)

            file_ext = Path(doc.original_filename).suffix.lower()
            dedupe_result = _dedupe_document(str(doc_id), local_path, session, file_ext=file_ext)

            create_audit_log("dedupe_completed", dedupe_result)
            logger.info("process_document dedupe complete doc_id=%s", doc_id)

            if dedupe_result.get("duplicate_confirmed"):
                update_document_status(DocumentStatus.DUPLICATE)
                create_audit_log("pipeline_stopped", {"reason": "duplicate_confirmed"})
                session.commit()
                return {"doc_id": doc_id, "status": "duplicate", "reason": "duplicate_confirmed"}

            if dedupe_result.get("duplicate_suspected"):
                flags.append("duplicate_suspected")

            create_audit_log("status_change", {"status": "docling_processing"})
            logger.info("process_document docling start doc_id=%s", doc_id)

            docling_start = time.monotonic()
            ocr_result = ocr_document(str(doc_id), file_path, doc.mime_type, local_path=local_path)
            docling_ms = (time.monotonic() - docling_start) * 1000
            logger.info("process_document docling complete doc_id=%s", doc_id)
            company_id = str(doc.company_id)
            artifact_prefix = f"extractions/{company_id}/{doc_id}"
            text_key = f"{artifact_prefix}/text.txt"
            markdown_key = f"{artifact_prefix}/document.md"
            tables_key = f"{artifact_prefix}/tables.json"

            s3_put_ms = 0.0
            store_intermediate = settings.STORE_INTERMEDIATE_ARTIFACTS
            if store_intermediate:
                start_put = time.monotonic()
                storage_client.upload_file(ocr_result.get("text", "").encode("utf-8"), text_key, content_type="text/plain")
                s3_put_ms += (time.monotonic() - start_put) * 1000

                markdown_value = ocr_result.get("markdown")
                if markdown_value:
                    start_put = time.monotonic()
                    storage_client.upload_file(markdown_value.encode("utf-8"), markdown_key, content_type="text/markdown")
                    s3_put_ms += (time.monotonic() - start_put) * 1000

                start_put = time.monotonic()
                storage_client.upload_file(
                    json.dumps(ocr_result.get("tables", []), ensure_ascii=True).encode("utf-8"),
                    tables_key,
                    content_type="application/json",
                )
                s3_put_ms += (time.monotonic() - start_put) * 1000
            else:
                markdown_value = ocr_result.get("markdown")

            create_audit_log(
                "ocr_completed",
                {
                    "text_length": len(ocr_result.get("text", "")),
                    "markdown_length": len(markdown_value or ""),
                    "tables_count": len(ocr_result.get("tables", [])),
                },
            )

            ocr_payload = {
                "text": ocr_result.get("text", ""),
                "markdown": ocr_result.get("markdown"),
                "tables": ocr_result.get("tables", []),
                "meta": ocr_result.get("meta", {}),
                "company_id": company_id if doc.company_id else "",
                "source": doc.source,
                "artifacts": {
                    "text_key": text_key if store_intermediate else None,
                    "markdown_key": markdown_key if (store_intermediate and markdown_value) else None,
                    "tables_key": tables_key if store_intermediate else None,
                },
                "backend": settings.EXTRACTOR_BACKEND,
            }

            create_audit_log("status_change", {"status": "extracting"})
            logger.info("process_document llm_extract start doc_id=%s", doc_id)

            llm_start = time.monotonic()
            extract_result = llm_extract(str(doc_id), ocr_payload)
            llm_ms = (time.monotonic() - llm_start) * 1000
            logger.info("process_document llm_extract complete doc_id=%s", doc_id)

            create_audit_log("extraction_completed", {"fields_extracted": len(extract_result.get("extracted_fields", {}))})

            extracted_fields = extract_result.get("extracted_fields", {})
            extracted_fields["_docling"] = {
                "artifacts": ocr_payload.get("artifacts"),
                "meta": ocr_payload.get("meta", {}),
                "backend": ocr_payload.get("backend"),
            }

            create_audit_log("status_change", {"status": "validating"})
            logger.info("process_document validate start doc_id=%s", doc_id)

            validate_start = time.monotonic()
            validate_result = validate_and_score(extracted_fields, ocr_payload)
            validate_ms = (time.monotonic() - validate_start) * 1000
            logger.info("process_document validate complete doc_id=%s", doc_id)

            create_audit_log("validation_completed", validate_result)

            confidence = validate_result.get("confidence", 0.0)
            vat_math_pass = validate_result.get("vat_math_pass", False)
            validation_flags = validate_result.get("flags", [])
            flags.extend(validation_flags)
            extract_flags = extract_result.get("flags", [])
            for flag in extract_flags:
                if flag not in flags:
                    flags.append(flag)

            if confidence >= 0.85 and vat_math_pass:
                final_status = DocumentStatus.PROCESSED
            elif 0.6 <= confidence <= 0.84:
                final_status = DocumentStatus.NEEDS_REVIEW
            else:
                final_status = DocumentStatus.NEEDS_REVIEW
                flags.append("low_confidence_or_vat_mismatch")

            if any(flag == "unknown_document_type" or flag.startswith("missing_") for flag in flags):
                final_status = DocumentStatus.NEEDS_REVIEW

            outputs_prefix = f"outputs/{company_id}/{doc_id}"
            extracted_key = f"{outputs_prefix}/extracted.json"

            pipeline_meta = extracted_fields.get("_meta", {})
            pipeline_meta.setdefault("timings", {})
            pipeline_meta["timings"].update(
                {
                    "s3_get_ms": round(s3_get_ms, 2),
                    "s3_put_ms": round(s3_put_ms, 2),
                    "docling_ms": round(docling_ms, 2),
                    "llm_ms": round(llm_ms, 2),
                    "validate_ms": round(validate_ms, 2),
                }
            )
            pipeline_meta.setdefault("retention", {})
            pipeline_meta["retention"].update(
                {
                    "store_intermediate_artifacts": store_intermediate,
                    "intermediate_retention_days": settings.INTERMEDIATE_RETENTION_DAYS,
                }
            )
            pipeline_meta.setdefault("artifacts", {})
            pipeline_meta["artifacts"]["extracted_json_key"] = extracted_key
            extracted_fields["_meta"] = pipeline_meta

            extracted_payload_bytes = json.dumps(extracted_fields, ensure_ascii=True).encode("utf-8")
            start_put = time.monotonic()
            storage_client.upload_file(extracted_payload_bytes, extracted_key, content_type="application/json")
            s3_put_ms += (time.monotonic() - start_put) * 1000

            extracted_fields["_meta"]["timings"]["s3_put_ms"] = round(s3_put_ms, 2)

            extraction_result = ExtractionResult(
                document_id=uuid_module.UUID(doc_id),
                version=1,
                extracted_json=extracted_fields,
                approved_json=None,
                confidence=confidence,
                flags=flags,
                created_at=datetime.now(timezone.utc),
            )
            session.add(extraction_result)

            update_document_status(final_status)

            doc_meta = doc.meta or {}
            doc_meta.setdefault("r2", {})
            doc_meta["r2"].update(
                {
                    "get_count": r2_counters.get("r2_get_count", 0),
                    "put_count": r2_counters.get("r2_put_count", 0),
                    "head_count": r2_counters.get("r2_head_count", 0),
                    "stage_cache_hit": r2_counters.get("stage_cache_hit", 0),
                    "stage_cache_miss": r2_counters.get("stage_cache_miss", 0),
                }
            )
            doc_meta["r2"]["backend"] = settings.STORAGE_BACKEND.lower()
            doc.meta = doc_meta

            logger.info(
                "S3_COUNTS doc_id=%s get=%s put=%s head=%s stage_hit=%s stage_miss=%s",
                doc_id,
                r2_counters.get("r2_get_count", 0),
                r2_counters.get("r2_put_count", 0),
                r2_counters.get("r2_head_count", 0),
                r2_counters.get("stage_cache_hit", 0),
                r2_counters.get("stage_cache_miss", 0),
            )

            create_audit_log(
                "pipeline_completed",
                {
                    "final_status": final_status.value,
                    "confidence": confidence,
                    "vat_math_pass": vat_math_pass,
                    "flags": flags,
                },
            )

            auto_run_ids = []
            auto_export_reason = "status_not_processed"
            if final_status == DocumentStatus.PROCESSED:
                auto_export_reason = "no_auto_destinations"
                auto_destinations = (
                    session.query(ExportDestination)
                    .filter(
                        ExportDestination.company_id == doc.company_id,
                        ExportDestination.enabled.is_(True),
                        ExportDestination.type == "google_sheets",
                        ExportDestination.auto_export.is_(True),
                    )
                    .all()
                )
                for destination in auto_destinations:
                    existing_run = (
                        session.query(ExportRun)
                        .filter(
                            ExportRun.document_id == doc.id,
                            ExportRun.destination_id == destination.id,
                        )
                        .order_by(ExportRun.created_at.desc())
                        .first()
                    )
                    if existing_run and existing_run.status == "success":
                        continue
                    if existing_run:
                        existing_run.status = "queued"
                        existing_run.attempts = 0
                        existing_run.last_error = None
                        run_id = existing_run.id
                    else:
                        run = ExportRun(
                            document_id=doc.id,
                            destination_id=destination.id,
                            status="queued",
                            attempts=0,
                            last_error=None,
                            payload_hash=None,
                            payload_s3_key=None,
                            result_json=None,
                            created_at=datetime.now(timezone.utc),
                        )
                        session.add(run)
                        session.flush()
                        run_id = run.id
                    auto_run_ids.append({"run_id": str(run_id), "destination_id": str(destination.id)})
                if auto_run_ids:
                    auto_export_reason = "scheduled"

            session.commit()

            if auto_run_ids:
                celery_app.send_task(
                    "worker.tasks.export_document",
                    args=[doc_id],
                    kwargs={"run_ids": auto_run_ids},
                )
                logger.info(
                    "AUTO_EXPORT_SCHEDULED doc_id=%s status=%s destinations=%s",
                    doc_id,
                    final_status.value,
                    auto_run_ids,
                )
            else:
                logger.info(
                    "AUTO_EXPORT_SKIPPED doc_id=%s status=%s reason=%s",
                    doc_id,
                    final_status.value,
                    auto_export_reason,
                )

            return {
                "doc_id": doc_id,
                "status": final_status.value,
                "confidence": confidence,
                "flags": flags,
            }

        except Exception as e:
            logger.exception(f"Error processing document {doc_id}: {e}")

            try:
                doc = session.query(Document).filter(Document.id == uuid_module.UUID(doc_id)).first()
                if doc:
                    doc.status = DocumentStatus.FAILED.value
                    doc.updated_at = datetime.now(timezone.utc)
                    doc.error_message = str(e)

                    audit_log = AuditLog(
                        doc_id=uuid_module.UUID(doc_id),
                        event_type="pipeline_error",
                        event_data={"error": str(e), "error_type": type(e).__name__},
                        created_at=datetime.now(timezone.utc),
                    )
                    session.add(audit_log)
                    session.commit()
            except Exception as db_error:
                logger.exception(f"Failed to update document status to error: {db_error}")

            return {"doc_id": doc_id, "status": "failed", "error": str(e)}
        finally:
            try:
                if storage_ctx:
                    storage_ctx.__exit__(None, None, None)
            except Exception:
                pass
            if local_path and settings.STORAGE_BACKEND.lower() != "local":
                try:
                    os.unlink(local_path)
                except Exception:
                    pass
