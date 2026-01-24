import uuid
from uuid import UUID

from fastapi import APIRouter, Depends, Path
from sqlalchemy.orm import Session

from api.dependencies import get_db, get_company_id
from db.models import ExportRun, ExportDestination

router = APIRouter(prefix="/exports", tags=["exports"])


@router.get("/{export_run_id}")
async def get_export_run(
    export_run_id: UUID = Path(...),
    company_id: str = Depends(get_company_id),
    db: Session = Depends(get_db),
):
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
        from fastapi import HTTPException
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
