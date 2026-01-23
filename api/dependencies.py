import uuid

from fastapi import Depends, Header, HTTPException, status
from sqlalchemy.orm import Session
from typing import Generator, Optional

from db.engine import SessionLocal
from storage import get_storage_client


def get_db() -> Generator[Session, None, None]:
    with SessionLocal() as session:
        try:
            yield session
        finally:
            pass


def get_storage():
    return get_storage_client()


async def get_company_id(x_company_id: Optional[str] = Header(None)) -> str:
    if not x_company_id:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="X-Company-Id header is required",
        )
    try:
        uuid.UUID(x_company_id)
    except (ValueError, TypeError):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="X-Company-Id must be a valid UUID",
        ) from None
    return x_company_id
