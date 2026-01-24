import os
import uuid
from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Depends, File, UploadFile, Query, status, Form
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session
from sqlalchemy import and_
from sqlalchemy.exc import SQLAlchemyError

from api.dependencies import get_db, get_storage, get_company_id
from storage import storage_context
from api.models.schemas import (
    DocumentResponse,
    DocumentListResponse,
    DocumentWithExtraction,
    ExtractionResponse,
    ApprovalRequest,
    DuplicateRequest,
)
from db.models import Document, ExtractionResult, DocumentStatus
from api.queue import celery_app

router = APIRouter(prefix="/documents", tags=["documents"])


@router.post("/upload", response_model=DocumentResponse, status_code=status.HTTP_201_CREATED)
async def upload_document(
    file: UploadFile = File(...),
    source_query: Optional[str] = Query(None, alias="source", pattern="^(web|email|whatsapp)$"),
    source_form: Optional[str] = Form(None),
    company_id: str = Depends(get_company_id),
    db: Session = Depends(get_db),
    storage = Depends(get_storage),
):
    source = source_query or source_form
    if not source:
        from fastapi import HTTPException
        raise HTTPException(status_code=422, detail="source is required")
    if source not in {"web", "email", "whatsapp"}:
        from fastapi import HTTPException
        raise HTTPException(status_code=422, detail="Invalid source")
    filename = file.filename or "upload"
    safe_filename = os.path.basename(filename) or "upload"
    doc_id = str(uuid.uuid4())
    storage_key = f"originals/{company_id}/{doc_id}/{safe_filename}"
    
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
        from fastapi import HTTPException
        raise HTTPException(
            status_code=500,
            detail=f"Database error while saving document. Check migrations. ({type(exc).__name__})",
        )
    
    celery_app.send_task(
        "worker.tasks.process_document",
        args=[doc_id, storage_key],
    )
    
    return document


@router.get("", response_model=DocumentListResponse)
async def list_documents(
    company_id: str = Depends(get_company_id),
    db: Session = Depends(get_db),
    status_filter: Optional[str] = Query(None, alias="status"),
    from_date: Optional[datetime] = Query(None),
    to_date: Optional[datetime] = Query(None),
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=100),
):
    query = db.query(Document).filter(Document.company_id == uuid.UUID(company_id))
    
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


@router.get("/{doc_id}", response_model=DocumentWithExtraction)
async def get_document(
    doc_id: str,
    company_id: str = Depends(get_company_id),
    db: Session = Depends(get_db),
):
    document = db.query(Document).filter(
        and_(Document.id == uuid.UUID(doc_id), Document.company_id == uuid.UUID(company_id))
    ).first()
    
    if not document:
        from fastapi import HTTPException
        raise HTTPException(status_code=404, detail="Document not found")
    
    extraction = db.query(ExtractionResult).filter(ExtractionResult.document_id == uuid.UUID(doc_id)).order_by(ExtractionResult.created_at.desc()).first()
    
    return DocumentWithExtraction(
        document=document,
        extraction=extraction,
    )


@router.get("/{doc_id}/artifacts")
async def get_document_artifacts(
    doc_id: str,
    company_id: str = Depends(get_company_id),
    db: Session = Depends(get_db),
    storage = Depends(get_storage),
):
    document = db.query(Document).filter(
        and_(Document.id == uuid.UUID(doc_id), Document.company_id == uuid.UUID(company_id))
    ).first()

    if not document:
        from fastapi import HTTPException
        raise HTTPException(status_code=404, detail="Document not found")

    artifacts = {}
    expires_in = 600

    with storage_context(doc_id=doc_id, company_id=company_id):
        original_key = document.storage_key
        if hasattr(storage, "generate_presigned_url"):
            artifacts["original"] = storage.generate_presigned_url(original_key, expires_in=expires_in)
        else:
            artifacts["original"] = None

        extracted_key = f"outputs/{company_id}/{doc_id}/extracted.json"
        if storage.file_exists(extracted_key):
            artifacts["extracted_json"] = storage.generate_presigned_url(extracted_key, expires_in=expires_in) if hasattr(storage, "generate_presigned_url") else None

        text_key = f"extractions/{company_id}/{doc_id}/text.txt"
        if storage.file_exists(text_key):
            artifacts["text"] = storage.generate_presigned_url(text_key, expires_in=expires_in) if hasattr(storage, "generate_presigned_url") else None

        markdown_key = f"extractions/{company_id}/{doc_id}/document.md"
        if storage.file_exists(markdown_key):
            artifacts["markdown"] = storage.generate_presigned_url(markdown_key, expires_in=expires_in) if hasattr(storage, "generate_presigned_url") else None

        tables_key = f"extractions/{company_id}/{doc_id}/tables.json"
        if storage.file_exists(tables_key):
            artifacts["tables"] = storage.generate_presigned_url(tables_key, expires_in=expires_in) if hasattr(storage, "generate_presigned_url") else None

    return {"doc_id": doc_id, "artifacts": artifacts, "expires_in_seconds": expires_in}


@router.get("/{doc_id}/download")
async def download_document_artifact(
    doc_id: str,
    name: str,
    company_id: str = Depends(get_company_id),
    db: Session = Depends(get_db),
    storage = Depends(get_storage),
):
    document = db.query(Document).filter(
        and_(Document.id == uuid.UUID(doc_id), Document.company_id == uuid.UUID(company_id))
    ).first()

    if not document:
        from fastapi import HTTPException
        raise HTTPException(status_code=404, detail="Document not found")

    key_map = {
        "original": document.storage_key,
        "extracted_json": f"outputs/{company_id}/{doc_id}/extracted.json",
        "text": f"extractions/{company_id}/{doc_id}/text.txt",
        "markdown": f"extractions/{company_id}/{doc_id}/document.md",
        "tables": f"extractions/{company_id}/{doc_id}/tables.json",
    }

    if name not in key_map:
        from fastapi import HTTPException
        raise HTTPException(status_code=400, detail="Invalid artifact name")

    key = key_map[name]
    if name != "original" and not storage.file_exists(key):
        from fastapi import HTTPException
        raise HTTPException(status_code=404, detail="Artifact not found")

    if hasattr(storage, "generate_presigned_url"):
        url = storage.generate_presigned_url(key, expires_in=600)
        if not url:
            from fastapi import HTTPException
            raise HTTPException(status_code=500, detail="Failed to generate presigned URL")
        return {"url": url}

    if hasattr(storage, "resolve_path"):
        local_path = storage.resolve_path(key)
        if not os.path.exists(local_path):
            from fastapi import HTTPException
            raise HTTPException(status_code=404, detail="Artifact not found")
        return FileResponse(local_path, filename=os.path.basename(local_path))

    from fastapi import HTTPException
    raise HTTPException(status_code=501, detail="Presigned URLs not supported by storage backend")


@router.post("/{doc_id}/export")
async def export_document(
    doc_id: str,
    company_id: str = Depends(get_company_id),
    db: Session = Depends(get_db),
):
    document = db.query(Document).filter(
        and_(Document.id == uuid.UUID(doc_id), Document.company_id == uuid.UUID(company_id))
    ).first()
    if not document:
        from fastapi import HTTPException
        raise HTTPException(status_code=404, detail="Document not found")

    from db.models import ExportDestination, ExportRun
    from api.queue import celery_app

    destinations = db.query(ExportDestination).filter(
        ExportDestination.company_id == uuid.UUID(company_id),
        ExportDestination.enabled.is_(True),
    ).all()

    if not destinations:
        return {"export_run_id": None, "status": "no_destinations"}

    run_ids = []
    for dest in destinations:
        existing_run = (
            db.query(ExportRun)
            .filter(ExportRun.document_id == document.id, ExportRun.destination_id == dest.id)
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

    celery_app.send_task("worker.tasks.export_document", args=[str(document.id)], kwargs={"run_ids": run_ids})

    return {"export_run_id": run_ids[0]["run_id"], "status": "queued", "run_ids": run_ids}


@router.post("/{doc_id}/approve", response_model=ExtractionResponse)
async def approve_document(
    doc_id: str,
    request: ApprovalRequest,
    company_id: str = Depends(get_company_id),
    db: Session = Depends(get_db),
):
    document = db.query(Document).filter(
        and_(Document.id == uuid.UUID(doc_id), Document.company_id == uuid.UUID(company_id))
    ).first()
    
    if not document:
        from fastapi import HTTPException
        raise HTTPException(status_code=404, detail="Document not found")
    
    latest_extraction = db.query(ExtractionResult).filter(ExtractionResult.document_id == uuid.UUID(doc_id)).order_by(ExtractionResult.created_at.desc()).first()
    
    extraction_data = request.extraction.model_dump()
    
    if latest_extraction:
        extraction = ExtractionResult(
            document_id=uuid.UUID(doc_id),
            version=latest_extraction.version + 1,
            extracted_json=latest_extraction.extracted_json,
            approved_json=extraction_data,
            confidence=latest_extraction.confidence,
            flags=latest_extraction.flags,
        )
    else:
        extraction = ExtractionResult(
            document_id=uuid.UUID(doc_id),
            version=1,
            extracted_json=extraction_data,
            approved_json=extraction_data,
            confidence=1.0,
            flags=[],
        )
    db.add(extraction)
    
    document.status = DocumentStatus.PROCESSED.value
    document.updated_at = datetime.utcnow()
    db.add(document)
    
    db.commit()
    db.refresh(extraction)
    
    return extraction


@router.post("/{doc_id}/mark-duplicate", response_model=DocumentResponse)
async def mark_duplicate(
    doc_id: str,
    request: DuplicateRequest,
    company_id: str = Depends(get_company_id),
    db: Session = Depends(get_db),
):
    document = db.query(Document).filter(
        and_(Document.id == uuid.UUID(doc_id), Document.company_id == uuid.UUID(company_id))
    ).first()
    
    if not document:
        from fastapi import HTTPException
        raise HTTPException(status_code=404, detail="Document not found")
    
    document.status = DocumentStatus.DUPLICATE.value
    document.duplicate_of_doc_id = uuid.UUID(request.original_doc_id) if request.original_doc_id else None
    document.updated_at = datetime.utcnow()
    db.add(document)
    
    db.commit()
    db.refresh(document)
    
    return document
