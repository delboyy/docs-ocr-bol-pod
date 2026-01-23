import uuid

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from api.dependencies import get_db
from db.models import Company

router = APIRouter(prefix="/companies", tags=["companies"])


@router.get("/default")
async def get_default_company(db: Session = Depends(get_db)):
    company = db.query(Company).order_by(Company.created_at.asc()).first()
    if not company:
        return {"company_id": None}
    return {"company_id": str(company.id)}
