import uuid

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from api.dependencies import get_db
from db.models import ExportRun

router = APIRouter(prefix="/exports", tags=["exports"])


@router.get("/{export_run_id}")
async def get_export_run(
    export_run_id: str,
    db: Session = Depends(get_db),
):
    run = db.query(ExportRun).filter(ExportRun.id == uuid.UUID(export_run_id)).first()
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
        "created_at": run.created_at.isoformat() if run.created_at else None,
    }
