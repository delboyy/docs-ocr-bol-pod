import uuid
from uuid import UUID
from datetime import datetime, timezone
from typing import Optional, List, Dict, Any

from fastapi import APIRouter, Depends, Path, Query, HTTPException
from sqlalchemy.orm import Session
from pydantic import BaseModel, Field

from api.dependencies import get_db, get_company_id
from db.models import ExportRun, ExportDestination, Document, ExtractionResult

router = APIRouter(prefix="/exports", tags=["exports"])


# Pydantic models
class TriggerExportRequest(BaseModel):
    """Request to trigger an export for a document."""
    document_id: UUID = Field(..., description="Document ID to export")
    destination_id: Optional[UUID] = Field(None, description="Specific destination ID (if omitted, exports to all enabled destinations)")
    force: bool = Field(False, description="Force re-export even if already successful")


class GoogleSheetsConfig(BaseModel):
    """Configuration for Google Sheets export."""
    spreadsheet_id: str = Field(..., description="Google Sheets spreadsheet ID")
    sheet_name: str = Field("Sheet1", description="Sheet name")
    headers: Optional[List[str]] = Field(None, description="Column headers")
    columns: Optional[Dict[str, Any] | List[str]] = Field(None, description="Column mapping")
    create_sheet_if_missing: bool = Field(False, description="Create sheet if it doesn't exist")
    create_header_if_missing: bool = Field(False, description="Create header row if missing")


class GoogleDocsConfig(BaseModel):
    """Configuration for Google Docs export."""
    template_id: Optional[str] = Field(None, description="Google Docs template ID")
    folder_id: Optional[str] = Field(None, description="Google Drive folder ID")
    document_name: str = Field("Export Document", description="Document name (supports placeholders)")
    share_with: Optional[List[str]] = Field(None, description="List of email addresses to share with")
    sections: Optional[List[Dict[str, Any]]] = Field(None, description="Document sections for from-scratch creation")


class EmailConfig(BaseModel):
    """Configuration for Email export."""
    to: str | List[str] = Field(..., description="Recipient email addresses")
    subject: str = Field("Export Data", description="Email subject (supports placeholders)")
    body: str = Field("Please find the attached export data.", description="Email body (supports placeholders)")
    from_email: Optional[str] = Field(None, description="Sender email (default: AWS_SES_FROM_EMAIL)")
    attachments: List[str] = Field(default_factory=lambda: ["json"], description="Attachment types: json, csv, pdf")
    csv_filename: Optional[str] = Field(None, description="CSV attachment filename")
    pdf_filename: Optional[str] = Field(None, description="PDF attachment filename")
    json_filename: Optional[str] = Field(None, description="JSON attachment filename")
    csv_delimiter: str = Field(",", description="CSV delimiter")
    csv_flatten_nested: bool = Field(True, description="Flatten nested structures in CSV")


class CreateDestinationRequest(BaseModel):
    """Request to create a new export destination."""
    name: str = Field(..., description="Destination name")
    type: str = Field(..., description="Destination type: webhook, google_sheets, google_docs, email")
    enabled: bool = Field(True, description="Enable/disable destination")
    auto_export: bool = Field(False, description="Auto-export on document processing")
    config: Dict[str, Any] = Field(..., description="Destination-specific configuration")
    template_id: Optional[UUID] = Field(None, description="Export template ID to use")


class UpdateDestinationRequest(BaseModel):
    """Request to update an export destination."""
    name: Optional[str] = None
    enabled: Optional[bool] = None
    auto_export: Optional[bool] = None
    config: Optional[Dict[str, Any]] = None
    template_id: Optional[UUID] = None


class WebhookExportRequest(BaseModel):
    """Request for one-time webhook export."""
    url: str = Field(..., description="Webhook URL")
    headers: Optional[Dict[str, str]] = Field(None, description="Additional HTTP headers")
    timeout_seconds: float = Field(10, description="Request timeout in seconds")
    max_retries: int = Field(3, description="Maximum retry attempts")


class OneTimeExportRequest(BaseModel):
    """Request for one-time export to any destination."""
    destination_type: str = Field(..., description="Destination type: webhook, google_sheets, google_docs, email")
    config: Dict[str, Any] = Field(..., description="Destination configuration")


# Existing endpoint
@router.get("/{export_run_id}")
async def get_export_run(
    export_run_id: UUID = Path(...),
    company_id: str = Depends(get_company_id),
    db: Session = Depends(get_db),
):
    """Get details of an export run."""
    run = (
        db.query(ExportRun)
        .join(ExportDestination, ExportRun.destination_id == ExportDestination.id)
        .filter(
            ExportRun.id == export_run_id,
            ExportDestination.company_id == uuid.UUID(company_id),
        )
        .first()
    )
    if not run:
        raise HTTPException(status_code=404, detail="Export run not found")

    return {
        "id": str(run.id),
        "document_id": str(run.document_id),
        "destination_id": str(run.destination_id),
        "status": run.status,
        "attempts": run.attempts,
        "last_error": run.last_error,
        "result_json": run.result_json,
        "created_at": run.created_at.isoformat() if run.created_at else None,
    }


# New endpoints
@router.post("/trigger")
async def trigger_export(
    request: TriggerExportRequest,
    company_id: str = Depends(get_company_id),
    db: Session = Depends(get_db),
):
    """
    Trigger export for a document.

    This creates an export task and queues it for processing.
    Returns the export run IDs for each destination.
    """
    from worker.tasks.export_document import export_document

    # Validate document exists
    document = (
        db.query(Document)
        .filter(
            Document.id == request.document_id,
            Document.company_id == uuid.UUID(company_id),
        )
        .first()
    )
    if not document:
        raise HTTPException(status_code=404, detail="Document not found")

    # Get destinations
    if request.destination_id:
        destinations = (
            db.query(ExportDestination)
            .filter(
                ExportDestination.id == request.destination_id,
                ExportDestination.company_id == uuid.UUID(company_id),
                ExportDestination.enabled.is_(True),
            )
            .all()
        )
    else:
        destinations = (
            db.query(ExportDestination)
            .filter(
                ExportDestination.company_id == uuid.UUID(company_id),
                ExportDestination.enabled.is_(True),
            )
            .all()
        )

    if not destinations:
        raise HTTPException(status_code=404, detail="No enabled export destinations found")

    # Create export runs
    run_ids = []
    for destination in destinations:
        run = ExportRun(
            document_id=document.id,
            destination_id=destination.id,
            status="pending",
            attempts=0,
            created_at=datetime.now(timezone.utc),
        )
        db.add(run)
        db.flush()
        run_ids.append({
            "run_id": str(run.id),
            "destination_id": str(destination.id),
            "destination_type": destination.type,
        })

    # Commit to create export runs
    db.commit()

    # Trigger async export task
    export_document.delay(str(document.id), force=request.force, run_ids=run_ids)

    return {
        "status": "triggered",
        "document_id": str(document.id),
        "export_runs": run_ids,
    }


@router.post("/one-time")
async def one_time_export(
    request: OneTimeExportRequest,
    document_id: UUID = Query(..., description="Document ID to export"),
    company_id: str = Depends(get_company_id),
    db: Session = Depends(get_db),
):
    """
    Perform a one-time export without saving destination configuration.

    Useful for testing or ad-hoc exports.
    Returns the export result directly.
    """
    # Get document and extraction
    document = (
        db.query(Document)
        .filter(
            Document.id == document_id,
            Document.company_id == uuid.UUID(company_id),
        )
        .first()
    )
    if not document:
        raise HTTPException(status_code=404, detail="Document not found")

    extraction = (
        db.query(ExtractionResult)
        .filter(ExtractionResult.document_id == document_id)
        .order_by(ExtractionResult.created_at.desc())
        .first()
    )
    if not extraction:
        raise HTTPException(status_code=404, detail="No extraction found for document")

    payload = extraction.approved_json or extraction.extracted_json

    # Perform export based on type
    try:
        if request.destination_type == "webhook":
            from worker.exports.webhook import send_webhook, WebhookExportError
            result = send_webhook(payload, request.config)
            return {"status": "success", "type": "webhook", "result": result}

        elif request.destination_type == "google_sheets":
            from worker.exports.google_sheets_exporter import (
                export_to_sheets,
                GoogleSheetsExportError,
            )
            result = export_to_sheets(payload, request.config)
            return {"status": "success", "type": "google_sheets", "result": result}

        elif request.destination_type == "google_docs":
            from worker.exports.google_docs_exporter import (
                export_to_docs,
                GoogleDocsExportError,
            )
            result = export_to_docs(payload, request.config)
            return {"status": "success", "type": "google_docs", "result": result}

        elif request.destination_type == "email":
            from worker.exports.email_exporter import (
                send_email,
                EmailExportError,
            )
            result = send_email(payload, request.config)
            return {"status": "success", "type": "email", "result": result}

        else:
            raise HTTPException(
                status_code=400,
                detail=f"Unsupported destination type: {request.destination_type}"
            )

    except Exception as exc:
        raise HTTPException(
            status_code=500,
            detail=f"Export failed: {str(exc)}"
        )


@router.get("/destinations")
async def list_destinations(
    company_id: str = Depends(get_company_id),
    db: Session = Depends(get_db),
    destination_type: Optional[str] = Query(None, description="Filter by destination type"),
    enabled_only: bool = Query(False, description="Only return enabled destinations"),
):
    """List all export destinations for the company."""
    query = db.query(ExportDestination).filter(
        ExportDestination.company_id == uuid.UUID(company_id)
    )

    if destination_type:
        query = query.filter(ExportDestination.type == destination_type)

    if enabled_only:
        query = query.filter(ExportDestination.enabled.is_(True))

    destinations = query.order_by(ExportDestination.created_at.desc()).all()

    return [
        {
            "id": str(dest.id),
            "name": dest.name,
            "type": dest.type,
            "enabled": dest.enabled,
            "auto_export": dest.auto_export,
            "config": dest.config_json,
            "template_id": str(dest.template_id) if dest.template_id else None,
            "created_at": dest.created_at.isoformat() if dest.created_at else None,
        }
        for dest in destinations
    ]


@router.post("/destinations")
async def create_destination(
    request: CreateDestinationRequest,
    company_id: str = Depends(get_company_id),
    db: Session = Depends(get_db),
):
    """Create a new export destination."""
    # Validate destination type
    valid_types = ["webhook", "google_sheets", "google_docs", "email"]
    if request.type not in valid_types:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid destination type. Must be one of: {', '.join(valid_types)}"
        )

    # Validate configuration based on type
    if request.type == "google_sheets":
        if "spreadsheet_id" not in request.config:
            raise HTTPException(
                status_code=400,
                detail="google_sheets config requires 'spreadsheet_id'"
            )
    elif request.type == "webhook":
        if "url" not in request.config:
            raise HTTPException(
                status_code=400,
                detail="webhook config requires 'url'"
            )
    elif request.type == "email":
        if "to" not in request.config:
            raise HTTPException(
                status_code=400,
                detail="email config requires 'to'"
            )

    # Create destination
    destination = ExportDestination(
        company_id=uuid.UUID(company_id),
        name=request.name,
        type=request.type,
        enabled=request.enabled,
        auto_export=request.auto_export,
        config_json=request.config,
        template_id=request.template_id,
        created_at=datetime.now(timezone.utc),
    )

    db.add(destination)
    db.commit()
    db.refresh(destination)

    return {
        "id": str(destination.id),
        "name": destination.name,
        "type": destination.type,
        "enabled": destination.enabled,
        "auto_export": destination.auto_export,
        "config": destination.config_json,
        "template_id": str(destination.template_id) if destination.template_id else None,
        "created_at": destination.created_at.isoformat() if destination.created_at else None,
    }


@router.get("/destinations/{destination_id}")
async def get_destination(
    destination_id: UUID = Path(...),
    company_id: str = Depends(get_company_id),
    db: Session = Depends(get_db),
):
    """Get details of a specific export destination."""
    destination = (
        db.query(ExportDestination)
        .filter(
            ExportDestination.id == destination_id,
            ExportDestination.company_id == uuid.UUID(company_id),
        )
        .first()
    )
    if not destination:
        raise HTTPException(status_code=404, detail="Destination not found")

    return {
        "id": str(destination.id),
        "name": destination.name,
        "type": destination.type,
        "enabled": destination.enabled,
        "auto_export": destination.auto_export,
        "config": destination.config_json,
        "template_id": str(destination.template_id) if destination.template_id else None,
        "created_at": destination.created_at.isoformat() if destination.created_at else None,
    }


@router.patch("/destinations/{destination_id}")
async def update_destination(
    request: UpdateDestinationRequest,
    destination_id: UUID = Path(...),
    company_id: str = Depends(get_company_id),
    db: Session = Depends(get_db),
):
    """Update an export destination."""
    destination = (
        db.query(ExportDestination)
        .filter(
            ExportDestination.id == destination_id,
            ExportDestination.company_id == uuid.UUID(company_id),
        )
        .first()
    )
    if not destination:
        raise HTTPException(status_code=404, detail="Destination not found")

    # Update fields
    if request.name is not None:
        destination.name = request.name
    if request.enabled is not None:
        destination.enabled = request.enabled
    if request.auto_export is not None:
        destination.auto_export = request.auto_export
    if request.config is not None:
        destination.config_json = request.config
    if request.template_id is not None:
        destination.template_id = request.template_id

    destination.updated_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(destination)

    return {
        "id": str(destination.id),
        "name": destination.name,
        "type": destination.type,
        "enabled": destination.enabled,
        "auto_export": destination.auto_export,
        "config": destination.config_json,
        "template_id": str(destination.template_id) if destination.template_id else None,
        "updated_at": destination.updated_at.isoformat() if destination.updated_at else None,
    }


@router.delete("/destinations/{destination_id}")
async def delete_destination(
    destination_id: UUID = Path(...),
    company_id: str = Depends(get_company_id),
    db: Session = Depends(get_db),
):
    """Delete an export destination."""
    destination = (
        db.query(ExportDestination)
        .filter(
            ExportDestination.id == destination_id,
            ExportDestination.company_id == uuid.UUID(company_id),
        )
        .first()
    )
    if not destination:
        raise HTTPException(status_code=404, detail="Destination not found")

    db.delete(destination)
    db.commit()

    return {"status": "deleted", "id": str(destination_id)}


@router.get("/destinations/{destination_id}/runs")
async def list_destination_runs(
    destination_id: UUID = Path(...),
    company_id: str = Depends(get_company_id),
    db: Session = Depends(get_db),
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
    status: Optional[str] = Query(None, description="Filter by status"),
):
    """List export runs for a specific destination."""
    # Validate destination exists
    destination = (
        db.query(ExportDestination)
        .filter(
            ExportDestination.id == destination_id,
            ExportDestination.company_id == uuid.UUID(company_id),
        )
        .first()
    )
    if not destination:
        raise HTTPException(status_code=404, detail="Destination not found")

    # Build query
    query = db.query(ExportRun).filter(
        ExportRun.destination_id == destination_id
    )

    if status:
        query = query.filter(ExportRun.status == status)

    runs = (
        query.order_by(ExportRun.created_at.desc())
        .limit(limit)
        .offset(offset)
        .all()
    )

    return {
        "destination_id": str(destination_id),
        "total": len(runs),
        "runs": [
            {
                "id": str(run.id),
                "document_id": str(run.document_id),
                "status": run.status,
                "attempts": run.attempts,
                "last_error": run.last_error,
                "result_json": run.result_json,
                "created_at": run.created_at.isoformat() if run.created_at else None,
            }
            for run in runs
        ],
    }
