import os
import uuid
from datetime import datetime
from typing import Optional, List

from fastapi import APIRouter, Depends, File, UploadFile, Query, status, Form, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field, field_validator
from sqlalchemy.orm import Session
from sqlalchemy import and_
from sqlalchemy.exc import SQLAlchemyError

from api.dependencies import get_db, get_storage, get_company_id
from storage import storage_context
from api.models.schemas import DocumentResponse, DocumentListResponse
from db.models import Document, DocumentStatus, ExtractionResult
from api.queue import celery_app

router = APIRouter(prefix="/claims", tags=["claims"])


# Claim-specific schemas
class ClaimData(BaseModel):
    """Schema for claim data."""
    claim_type: str = Field(..., pattern="damage|loss|shortage", description="Type of claim")
    claim_reference: Optional[str] = Field(None, description="Unique claim reference number")
    shipment_reference: str = Field(..., description="Related shipment reference")
    bol_number: Optional[str] = Field(None, description="Related Bill of Lading number")
    bol_document_id: Optional[str] = Field(None, description="Document ID for linked BOL")
    pod_document_id: Optional[str] = Field(None, description="Document ID for linked POD")
    carrier: str = Field(..., description="Carrier name")
    vessel: Optional[str] = Field(None, description="Vessel name (for ocean freight)")
    voyage: Optional[str] = Field(None, description="Voyage number (for ocean freight)")
    incident_date: Optional[datetime] = Field(None, description="Date of incident")
    incident_location: Optional[str] = Field(None, description="Location of incident")
    nature_of_damage: Optional[str] = Field(None, description="Description of damage or loss")
    claimed_amount: Optional[float] = Field(None, ge=0, description="Amount being claimed")
    currency: Optional[str] = Field(None, description="Currency of claimed amount")
    claimant_contact: Optional[str] = Field(None, description="Contact information for claimant")
    carrier_contact: Optional[str] = Field(None, description="Contact information for carrier")

    @field_validator("currency")
    @classmethod
    def validate_currency(cls, v):
        valid_currencies = [
            "AED", "USD", "EUR", "GBP", "SAR", "QAR",
            "KWD", "BHD", "OMR", "EGP", "JOD", "LBP",
        ]
        if v is not None and v not in valid_currencies:
            raise ValueError(f"Invalid currency. Must be one of: {', '.join(valid_currencies)}")
        return v


class ClaimCreateRequest(BaseModel):
    """Schema for creating a new claim."""
    claim_data: ClaimData
    description: Optional[str] = Field(None, description="Additional claim description")


class ClaimUpdateRequest(BaseModel):
    """Schema for updating a claim."""
    claim_data: Optional[ClaimData] = None
    status: Optional[str] = Field(None, pattern="draft|submitted|under_review|approved|rejected|closed")
    notes: Optional[str] = None


class ClaimResponse(BaseModel):
    """Schema for claim response."""
    id: uuid.UUID
    company_id: uuid.UUID
    source: str
    original_filename: str
    storage_key: str
    mime_type: Optional[str] = None
    status: str
    created_at: datetime
    updated_at: datetime
    claim_data: Optional[dict] = None
    extraction: Optional[ExtractionResult] = None

    class Config:
        from_attributes = True


class ClaimListResponse(BaseModel):
    """Schema for list of claims."""
    claims: List[DocumentResponse]
    total: int
    page: int
    page_size: int


@router.post("/create", response_model=DocumentResponse, status_code=status.HTTP_201_CREATED)
async def create_claim(
    request: ClaimCreateRequest,
    company_id: str = Depends(get_company_id),
    db: Session = Depends(get_db),
):
    """
    Create a new freight claim.
    
    Creates a claim record with the provided claim data. Optionally links to BOL and POD documents.
    """
    claim_id = str(uuid.uuid4())
    
    # Validate linked documents exist if provided
    if request.claim_data.bol_document_id:
        bol_doc = db.query(Document).filter(
            and_(
                Document.id == uuid.UUID(request.claim_data.bol_document_id),
                Document.company_id == uuid.UUID(company_id),
                Document.storage_key.like("bol/%")
            )
        ).first()
        if not bol_doc:
            raise HTTPException(status_code=404, detail="Linked BOL document not found")
    
    if request.claim_data.pod_document_id:
        pod_doc = db.query(Document).filter(
            and_(
                Document.id == uuid.UUID(request.claim_data.pod_document_id),
                Document.company_id == uuid.UUID(company_id),
                Document.storage_key.like("pod/%")
            )
        ).first()
        if not pod_doc:
            raise HTTPException(status_code=404, detail="Linked POD document not found")
    
    storage_key = f"claims/{company_id}/{claim_id}/claim.json"
    
    document = Document(
        id=uuid.UUID(claim_id),
        company_id=uuid.UUID(company_id),
        source="web",
        original_filename=f"claim_{claim_id}.json",
        storage_key=storage_key,
        mime_type="application/json",
        status="draft",
        meta={
            "claim_data": request.claim_data.model_dump(),
            "description": request.description,
        },
    )
    
    try:
        db.add(document)
        db.commit()
        db.refresh(document)
    except SQLAlchemyError as exc:
        db.rollback()
        raise HTTPException(
            status_code=500,
            detail=f"Database error while creating claim. Check migrations. ({type(exc).__name__})",
        )
    
    # Trigger background processing for claim creation
    celery_app.send_task(
        "worker.tasks.process_claim",
        args=[claim_id],
    )
    
    return document


@router.post("/upload", response_model=DocumentResponse, status_code=status.HTTP_201_CREATED)
async def upload_claim_document(
    file: UploadFile = File(...),
    source_query: Optional[str] = Query(None, alias="source", pattern="^(web|email|whatsapp)$"),
    source_form: Optional[str] = Form(None),
    company_id: str = Depends(get_company_id),
    db: Session = Depends(get_db),
    storage = Depends(get_storage),
):
    """
    Upload a freight claim document for processing.
    
    The document will be stored and processed asynchronously by a worker task.
    Supported sources: web, email, whatsapp
    """
    source = source_query or source_form
    if not source:
        raise HTTPException(status_code=422, detail="source is required")
    if source not in {"web", "email", "whatsapp"}:
        raise HTTPException(status_code=422, detail="Invalid source")
    
    filename = file.filename or "claim_upload"
    safe_filename = os.path.basename(filename) or "claim_upload"
    doc_id = str(uuid.uuid4())
    storage_key = f"claims/{company_id}/{doc_id}/{safe_filename}"
    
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
            detail=f"Database error while saving claim document. Check migrations. ({type(exc).__name__})",
        )
    
    # Trigger background processing
    celery_app.send_task(
        "worker.tasks.process_claim",
        args=[doc_id, storage_key],
    )
    
    return document


@router.get("", response_model=ClaimListResponse)
async def list_claims(
    company_id: str = Depends(get_company_id),
    db: Session = Depends(get_db),
    status_filter: Optional[str] = Query(None, alias="status"),
    claim_type: Optional[str] = Query(None, alias="claim_type"),
    from_date: Optional[datetime] = Query(None),
    to_date: Optional[datetime] = Query(None),
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=100),
):
    """
    List all freight claims for the company.
    
    Supports filtering by status, claim type, and date range.
    """
    query = db.query(Document).filter(
        and_(
            Document.company_id == uuid.UUID(company_id),
            Document.storage_key.like("claims/%")
        )
    )
    
    if status_filter:
        query = query.filter(Document.status == status_filter)
    
    if from_date:
        query = query.filter(Document.created_at >= from_date)
    
    if to_date:
        query = query.filter(Document.created_at <= to_date)
    
    # Filter by claim type in metadata if provided
    if claim_type:
        query = query.filter(Document.meta["claim_data"]["claim_type"].astext == claim_type)
    
    total = query.count()
    documents = query.order_by(Document.created_at.desc()).offset((page - 1) * page_size).limit(page_size).all()
    
    return ClaimListResponse(
        claims=documents,
        total=total,
        page=page,
        page_size=page_size,
    )


@router.get("/{claim_id}", response_model=DocumentResponse)
async def get_claim(
    claim_id: str,
    company_id: str = Depends(get_company_id),
    db: Session = Depends(get_db),
):
    """
    Retrieve a specific claim by ID.
    """
    document = db.query(Document).filter(
        and_(
            Document.id == uuid.UUID(claim_id),
            Document.company_id == uuid.UUID(company_id),
            Document.storage_key.like("claims/%")
        )
    ).first()
    
    if not document:
        raise HTTPException(status_code=404, detail="Claim not found")
    
    return document


@router.get("/{claim_id}/status", response_model=dict)
async def get_claim_status(
    claim_id: str,
    company_id: str = Depends(get_company_id),
    db: Session = Depends(get_db),
):
    """
    Get the processing status of a claim.
    """
    document = db.query(Document).filter(
        and_(
            Document.id == uuid.UUID(claim_id),
            Document.company_id == uuid.UUID(company_id),
            Document.storage_key.like("claims/%")
        )
    ).first()
    
    if not document:
        raise HTTPException(status_code=404, detail="Claim not found")
    
    extraction = db.query(ExtractionResult).filter(
        ExtractionResult.document_id == uuid.UUID(claim_id)
    ).order_by(ExtractionResult.created_at.desc()).first()
    
    return {
        "claim_id": claim_id,
        "status": document.status,
        "created_at": document.created_at,
        "updated_at": document.updated_at,
        "error_message": document.error_message,
        "claim_data": document.meta.get("claim_data") if document.meta else None,
        "extraction": {
            "confidence": extraction.confidence if extraction else None,
            "flags": extraction.flags if extraction else [],
        } if extraction else None,
    }


@router.put("/{claim_id}", response_model=DocumentResponse)
async def update_claim(
    claim_id: str,
    request: ClaimUpdateRequest,
    company_id: str = Depends(get_company_id),
    db: Session = Depends(get_db),
):
    """
    Update a claim.
    
    Allows updating claim data, status, and adding notes.
    """
    document = db.query(Document).filter(
        and_(
            Document.id == uuid.UUID(claim_id),
            Document.company_id == uuid.UUID(company_id),
            Document.storage_key.like("claims/%")
        )
    ).first()
    
    if not document:
        raise HTTPException(status_code=404, detail="Claim not found")
    
    # Update claim data in metadata if provided
    if request.claim_data:
        if not document.meta:
            document.meta = {}
        document.meta["claim_data"] = request.claim_data.model_dump()
    
    # Update status if provided
    if request.status:
        document.status = request.status
    
    # Update notes in metadata if provided
    if request.notes:
        if not document.meta:
            document.meta = {}
        document.meta["notes"] = request.notes
    
    document.updated_at = datetime.utcnow()
    
    try:
        db.add(document)
        db.commit()
        db.refresh(document)
    except SQLAlchemyError as exc:
        db.rollback()
        raise HTTPException(
            status_code=500,
            detail=f"Database error while updating claim. ({type(exc).__name__})",
        )
    
    return document


@router.get("/{claim_id}/artifacts")
async def get_claim_artifacts(
    claim_id: str,
    company_id: str = Depends(get_company_id),
    db: Session = Depends(get_db),
    storage = Depends(get_storage),
):
    """
    Get presigned URLs for all artifacts of a claim.
    
    Returns URLs for original file, extracted JSON, text, markdown, and tables.
    """
    document = db.query(Document).filter(
        and_(
            Document.id == uuid.UUID(claim_id),
            Document.company_id == uuid.UUID(company_id),
            Document.storage_key.like("claims/%")
        )
    ).first()

    if not document:
        raise HTTPException(status_code=404, detail="Claim not found")

    artifacts = {}
    expires_in = 600

    with storage_context(doc_id=claim_id, company_id=company_id):
        original_key = document.storage_key
        if hasattr(storage, "generate_presigned_url"):
            artifacts["original"] = storage.generate_presigned_url(original_key, expires_in=expires_in)
        else:
            artifacts["original"] = None

        extracted_key = f"claims/outputs/{company_id}/{claim_id}/extracted.json"
        if storage.file_exists(extracted_key):
            artifacts["extracted_json"] = storage.generate_presigned_url(extracted_key, expires_in=expires_in) if hasattr(storage, "generate_presigned_url") else None

        text_key = f"claims/extractions/{company_id}/{claim_id}/text.txt"
        if storage.file_exists(text_key):
            artifacts["text"] = storage.generate_presigned_url(text_key, expires_in=expires_in) if hasattr(storage, "generate_presigned_url") else None

        markdown_key = f"claims/extractions/{company_id}/{claim_id}/document.md"
        if storage.file_exists(markdown_key):
            artifacts["markdown"] = storage.generate_presigned_url(markdown_key, expires_in=expires_in) if hasattr(storage, "generate_presigned_url") else None

        tables_key = f"claims/extractions/{company_id}/{claim_id}/tables.json"
        if storage.file_exists(tables_key):
            artifacts["tables"] = storage.generate_presigned_url(tables_key, expires_in=expires_in) if hasattr(storage, "generate_presigned_url") else None

    return {"claim_id": claim_id, "artifacts": artifacts, "expires_in_seconds": expires_in}


@router.get("/{claim_id}/download")
async def download_claim_artifact(
    claim_id: str,
    name: str,
    company_id: str = Depends(get_company_id),
    db: Session = Depends(get_db),
    storage = Depends(get_storage),
):
    """
    Download or get a presigned URL for a specific claim artifact.
    
    Supported artifact names: original, extracted_json, text, markdown, tables
    """
    document = db.query(Document).filter(
        and_(
            Document.id == uuid.UUID(claim_id),
            Document.company_id == uuid.UUID(company_id),
            Document.storage_key.like("claims/%")
        )
    ).first()

    if not document:
        raise HTTPException(status_code=404, detail="Claim not found")

    key_map = {
        "original": document.storage_key,
        "extracted_json": f"claims/outputs/{company_id}/{claim_id}/extracted.json",
        "text": f"claims/extractions/{company_id}/{claim_id}/text.txt",
        "markdown": f"claims/extractions/{company_id}/{claim_id}/document.md",
        "tables": f"claims/extractions/{company_id}/{claim_id}/tables.json",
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


@router.post("/{claim_id}/export")
async def export_claim(
    claim_id: str,
    company_id: str = Depends(get_company_id),
    db: Session = Depends(get_db),
):
    """
    Export a claim to configured export destinations.
    
    This will trigger an asynchronous export task for each enabled destination.
    """
    document = db.query(Document).filter(
        and_(
            Document.id == uuid.UUID(claim_id),
            Document.company_id == uuid.UUID(company_id),
            Document.storage_key.like("claims/%")
        )
    ).first()
    
    if not document:
        raise HTTPException(status_code=404, detail="Claim not found")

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

    celery_app.send_task("worker.tasks.export_claim", args=[str(document.id)], kwargs={"run_ids": run_ids})

    return {"export_run_id": run_ids[0]["run_id"], "status": "queued", "run_ids": run_ids}
