import os
import uuid
from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Depends, File, UploadFile, Query, status, Form, HTTPException
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session
from sqlalchemy import and_
from sqlalchemy.exc import SQLAlchemyError

from api.dependencies import get_db, get_storage, get_company_id
from storage import storage_context
from api.models.schemas import DocumentResponse, DocumentListResponse
from db.models import Document, DocumentStatus
from api.queue import celery_app

router = APIRouter(prefix="/pod", tags=["pod"])


@router.post("/upload", response_model=DocumentResponse, status_code=status.HTTP_201_CREATED)
async def upload_pod(
    file: UploadFile = File(...),
    source_query: Optional[str] = Query(None, alias="source", pattern="^(web|email|whatsapp)$"),
    source_form: Optional[str] = Form(None),
    company_id: str = Depends(get_company_id),
    db: Session = Depends(get_db),
    storage = Depends(get_storage),
):
    """
    Upload a Proof of Delivery document for processing.
    
    The document will be stored and processed asynchronously by a worker task.
    Supported sources: web, email, whatsapp
    """
    source = source_query or source_form
    if not source:
        raise HTTPException(status_code=422, detail="source is required")
    if source not in {"web", "email", "whatsapp"}:
        raise HTTPException(status_code=422, detail="Invalid source")
    
    filename = file.filename or "pod_upload"
    safe_filename = os.path.basename(filename) or "pod_upload"
    doc_id = str(uuid.uuid4())
    storage_key = f"pod/{company_id}/{doc_id}/{safe_filename}"
    
    with storage_context(doc_id=doc_id, company_id=company_id):
        storage.upload_fileobj(file.file, storage_key, content_type=file.content_type)
    
    document = Document(
        id=uuid.UUID(doc_id),
        company_id=uuid.UUID(company_id),
        source=source,
        original_filename=filename,
        storage_key=storage_key,
        mime_type=file.content_type,
        status=DocumentStatus.UPLOADED.value,
    )
    
    try:
        db.add(document)
        db.commit()
        db.refresh(document)
    except SQLAlchemyError as exc:
        db.rollback()
        raise HTTPException(
            status_code=500,
            detail=f"Database error while saving POD document. Check migrations. ({type(exc).__name__})",
        )
    
    # Trigger background processing
    celery_app.send_task(
        "worker.tasks.process_pod",
        args=[doc_id, storage_key],
    )
    
    return document


@router.get("", response_model=DocumentListResponse)
async def list_pods(
    company_id: str = Depends(get_company_id),
    db: Session = Depends(get_db),
    status_filter: Optional[str] = Query(None, alias="status"),
    from_date: Optional[datetime] = Query(None),
    to_date: Optional[datetime] = Query(None),
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=100),
):
    """
    List all Proof of Delivery documents for the company.
    
    Supports filtering by status and date range.
    """
    query = db.query(Document).filter(
        and_(
            Document.company_id == uuid.UUID(company_id),
            Document.storage_key.like("pod/%")
        )
    )
    
    if status_filter:
        query = query.filter(Document.status == status_filter)
    
    if from_date:
        query = query.filter(Document.created_at >= from_date)
    
    if to_date:
        query = query.filter(Document.created_at <= to_date)
    
    total = query.count()
    documents = query.order_by(Document.created_at.desc()).offset((page - 1) * page_size).limit(page_size).all()
    
    return DocumentListResponse(
        documents=documents,
        total=total,
        page=page,
        page_size=page_size,
    )


@router.get("/{pod_id}", response_model=DocumentResponse)
async def get_pod(
    pod_id: str,
    company_id: str = Depends(get_company_id),
    db: Session = Depends(get_db),
):
    """
    Retrieve a specific Proof of Delivery document by ID.
    """
    document = db.query(Document).filter(
        and_(
            Document.id == uuid.UUID(pod_id),
            Document.company_id == uuid.UUID(company_id),
            Document.storage_key.like("pod/%")
        )
    ).first()
    
    if not document:
        raise HTTPException(status_code=404, detail="POD document not found")
    
    return document


@router.get("/{pod_id}/status", response_model=dict)
async def get_pod_status(
    pod_id: str,
    company_id: str = Depends(get_company_id),
    db: Session = Depends(get_db),
):
    """
    Get the processing status of a Proof of Delivery document.
    """
    document = db.query(Document).filter(
        and_(
            Document.id == uuid.UUID(pod_id),
            Document.company_id == uuid.UUID(company_id),
            Document.storage_key.like("pod/%")
        )
    ).first()
    
    if not document:
        raise HTTPException(status_code=404, detail="POD document not found")
    
    return {
        "pod_id": pod_id,
        "status": document.status,
        "created_at": document.created_at,
        "updated_at": document.updated_at,
        "error_message": document.error_message,
    }


@router.get("/{pod_id}/artifacts")
async def get_pod_artifacts(
    pod_id: str,
    company_id: str = Depends(get_company_id),
    db: Session = Depends(get_db),
    storage = Depends(get_storage),
):
    """
    Get presigned URLs for all artifacts of a Proof of Delivery document.
    
    Returns URLs for original file, extracted JSON, text, markdown, and tables.
    """
    document = db.query(Document).filter(
        and_(
            Document.id == uuid.UUID(pod_id),
            Document.company_id == uuid.UUID(company_id),
            Document.storage_key.like("pod/%")
        )
    ).first()

    if not document:
        raise HTTPException(status_code=404, detail="POD document not found")

    artifacts = {}
    expires_in = 600

    with storage_context(doc_id=pod_id, company_id=company_id):
        original_key = document.storage_key
        if hasattr(storage, "generate_presigned_url"):
            artifacts["original"] = storage.generate_presigned_url(original_key, expires_in=expires_in)
        else:
            artifacts["original"] = None

        extracted_key = f"pod/outputs/{company_id}/{pod_id}/extracted.json"
        if storage.file_exists(extracted_key):
            artifacts["extracted_json"] = storage.generate_presigned_url(extracted_key, expires_in=expires_in) if hasattr(storage, "generate_presigned_url") else None

        text_key = f"pod/extractions/{company_id}/{pod_id}/text.txt"
        if storage.file_exists(text_key):
            artifacts["text"] = storage.generate_presigned_url(text_key, expires_in=expires_in) if hasattr(storage, "generate_presigned_url") else None

        markdown_key = f"pod/extractions/{company_id}/{pod_id}/document.md"
        if storage.file_exists(markdown_key):
            artifacts["markdown"] = storage.generate_presigned_url(markdown_key, expires_in=expires_in) if hasattr(storage, "generate_presigned_url") else None

        tables_key = f"pod/extractions/{company_id}/{pod_id}/tables.json"
        if storage.file_exists(tables_key):
            artifacts["tables"] = storage.generate_presigned_url(tables_key, expires_in=expires_in) if hasattr(storage, "generate_presigned_url") else None

    return {"pod_id": pod_id, "artifacts": artifacts, "expires_in_seconds": expires_in}


@router.get("/{pod_id}/download")
async def download_pod_artifact(
    pod_id: str,
    name: str,
    company_id: str = Depends(get_company_id),
    db: Session = Depends(get_db),
    storage = Depends(get_storage),
):
    """
    Download or get a presigned URL for a specific POD artifact.
    
    Supported artifact names: original, extracted_json, text, markdown, tables
    """
    document = db.query(Document).filter(
        and_(
            Document.id == uuid.UUID(pod_id),
            Document.company_id == uuid.UUID(company_id),
            Document.storage_key.like("pod/%")
        )
    ).first()

    if not document:
        raise HTTPException(status_code=404, detail="POD document not found")

    key_map = {
        "original": document.storage_key,
        "extracted_json": f"pod/outputs/{company_id}/{pod_id}/extracted.json",
        "text": f"pod/extractions/{company_id}/{pod_id}/text.txt",
        "markdown": f"pod/extractions/{company_id}/{pod_id}/document.md",
        "tables": f"pod/extractions/{company_id}/{pod_id}/tables.json",
    }

    if name not in key_map:
        raise HTTPException(status_code=400, detail="Invalid artifact name")

    key = key_map[name]
    if name != "original" and not storage.file_exists(key):
        raise HTTPException(status_code=404, detail="Artifact not found")

    if hasattr(storage, "generate_presigned_url"):
        url = storage.generate_presigned_url(key, expires_in=600)
        if not url:
            raise HTTPException(status_code=500, detail="Failed to generate presigned URL")
        return {"url": url}

    if hasattr(storage, "resolve_path"):
        local_path = storage.resolve_path(key)
        if not os.path.exists(local_path):
            raise HTTPException(status_code=404, detail="Artifact not found")
        return FileResponse(local_path, filename=os.path.basename(local_path))

    raise HTTPException(status_code=501, detail="Presigned URLs not supported by storage backend")


@router.post("/{pod_id}/export")
async def export_pod(
    pod_id: str,
    company_id: str = Depends(get_company_id),
    db: Session = Depends(get_db),
):
    """
    Export a Proof of Delivery document to configured export destinations.
    
    This will trigger an asynchronous export task for each enabled destination.
    """
    document = db.query(Document).filter(
        and_(
            Document.id == uuid.UUID(pod_id),
            Document.company_id == uuid.UUID(company_id),
            Document.storage_key.like("pod/%")
        )
    ).first()
    
    if not document:
        raise HTTPException(status_code=404, detail="POD document not found")

    from db.models import ExportDestination, ExportRun

    destinations = db.query(ExportDestination).filter(
        and_(
            ExportDestination.company_id == uuid.UUID(company_id),
            ExportDestination.enabled.is_(True),
        )
    ).all()

    if not destinations:
        return {"export_run_id": None, "status": "no_destinations"}

    run_ids = []
    for dest in destinations:
        existing_run = (
            db.query(ExportRun)
            .filter(
                and_(
                    ExportRun.document_id == document.id,
                    ExportRun.destination_id == dest.id
                )
            )
            .order_by(ExportRun.created_at.desc())
            .first()
        )
        if existing_run:
            if existing_run.status == "success":
                continue
            existing_run.status = "queued"
            existing_run.attempts = 0
            existing_run.last_error = None
            run_id = existing_run.id
        else:
            run = ExportRun(
                document_id=document.id,
                destination_id=dest.id,
                status="queued",
                attempts=0,
                last_error=None,
                payload_hash=None,
                payload_s3_key=None,
                result_json=None,
                created_at=datetime.utcnow(),
            )
            db.add(run)
            db.flush()
            run_id = run.id
        run_ids.append({"run_id": str(run_id), "destination_id": str(dest.id)})

    if not run_ids:
        return {"export_run_id": None, "status": "skipped"}
    db.commit()

    celery_app.send_task("worker.tasks.export_pod", args=[str(document.id)], kwargs={"run_ids": run_ids})

    return {"export_run_id": run_ids[0]["run_id"], "status": "queued", "run_ids": run_ids}
