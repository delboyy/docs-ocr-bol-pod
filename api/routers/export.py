import csv
import io
import uuid
from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Depends, Query
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session
from sqlalchemy import and_

from api.dependencies import get_db, get_company_id
from api.models.schemas import ExportQuery
from db.models import Document, ExtractionResult

router = APIRouter(prefix="/export", tags=["export"])


@router.get("/csv")
async def export_csv(
    company_id: str = Depends(get_company_id),
    db: Session = Depends(get_db),
    from_date: Optional[datetime] = Query(None),
    to_date: Optional[datetime] = Query(None),
):
    query = db.query(Document).join(ExtractionResult).filter(
        and_(
            Document.company_id == uuid.UUID(company_id),
            Document.status == "processed",
        )
    )
    
    if from_date:
        query = query.filter(Document.created_at >= from_date)
    
    if to_date:
        query = query.filter(Document.created_at <= to_date)
    
    documents = query.all()
    
    output = io.StringIO()
    writer = csv.writer(output)
    
    writer.writerow([
        "doc_id",
        "company_id",
        "source",
        "vendor_name",
        "invoice_number",
        "doc_type",
        "date",
        "currency",
        "subtotal",
        "vat_amount",
        "total",
        "supplier_trn",
        "confidence",
        "flags",
        "notes",
        "created_at",
    ])
    
    for doc in documents:
        extraction = doc.extraction_results[0] if doc.extraction_results else None
        extraction_data = {}
        if extraction:
            extraction_data = extraction.approved_json or extraction.extracted_json or {}

        writer.writerow([
            doc.id,
            doc.company_id,
            doc.source or "",
            extraction_data.get("vendor_name"),
            extraction_data.get("invoice_number"),
            extraction_data.get("doc_type"),
            extraction_data.get("date"),
            extraction_data.get("currency"),
            extraction_data.get("subtotal"),
            extraction_data.get("vat_amount"),
            extraction_data.get("total"),
            extraction_data.get("supplier_trn"),
            extraction.confidence if extraction else None,
            ",".join(extraction.flags) if extraction and extraction.flags else "",
            "",
            doc.created_at.isoformat() if doc.created_at else "",
        ])
    
    output.seek(0)
    
    return StreamingResponse(
        io.BytesIO(output.getvalue().encode("utf-8")),
        media_type="text/csv",
        headers={
            "Content-Disposition": f'attachment; filename="export_{datetime.now().strftime("%Y%m%d_%H%M%S")}.csv"'
        },
    )

