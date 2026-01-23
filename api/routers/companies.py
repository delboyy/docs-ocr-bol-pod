import uuid

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from pydantic import BaseModel, Field

from api.dependencies import get_db
from db.models import Company, ExportDestination

router = APIRouter(prefix="/companies", tags=["companies"])

DEFAULT_SHEET_COLUMNS = [
    "doc_id",
    "vendor_name",
    "invoice_number",
    "date",
    "subtotal",
    "vat_amount",
    "total",
    "currency",
    "doc_type",
    "source",
]


class GoogleSheetsDestinationRequest(BaseModel):
    spreadsheet_id: str = Field(..., min_length=1)
    sheet_name: str = Field(default="Sheet1", min_length=1)
    auto_export: bool = True
    create_header_if_missing: bool = True


@router.get("/default")
async def get_default_company(db: Session = Depends(get_db)):
    company = db.query(Company).order_by(Company.created_at.asc()).first()
    if not company:
        return {"company_id": None}
    return {"company_id": str(company.id)}


@router.post("/default/destination/google_sheets")
async def set_default_google_sheets_destination(
    request: GoogleSheetsDestinationRequest,
    db: Session = Depends(get_db),
):
    company = db.query(Company).order_by(Company.created_at.asc()).first()
    if not company:
        raise HTTPException(status_code=404, detail="No default company found")

    config_json = {
        "spreadsheet_id": request.spreadsheet_id,
        "sheet_name": request.sheet_name,
        "create_header_if_missing": request.create_header_if_missing,
        "columns": DEFAULT_SHEET_COLUMNS,
    }

    destination = (
        db.query(ExportDestination)
        .filter(
            ExportDestination.company_id == company.id,
            ExportDestination.type == "google_sheets",
        )
        .first()
    )

    if destination:
        destination.config_json = config_json
        destination.enabled = True
        destination.auto_export = request.auto_export
    else:
        destination = ExportDestination(
            company_id=company.id,
            type="google_sheets",
            enabled=True,
            auto_export=request.auto_export,
            config_json=config_json,
        )
        db.add(destination)

    db.commit()
    db.refresh(destination)

    return {
        "destination_id": str(destination.id),
        "company_id": str(company.id),
        "auto_export": destination.auto_export,
        "config_json": destination.config_json,
    }
