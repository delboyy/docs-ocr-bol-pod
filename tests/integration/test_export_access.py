import uuid
from datetime import datetime, timezone

import pytest

from db.models import Company, Document, DocumentStatus, ExportDestination, ExportRun


def _create_company(db_session, name: str) -> Company:
    company = Company(id=uuid.uuid4(), name=name)
    db_session.add(company)
    db_session.flush()
    return company


def _create_document(db_session, company_id: uuid.UUID) -> Document:
    doc = Document(
        company_id=company_id,
        source="web",
        status=DocumentStatus.PROCESSED.value,
        original_filename="test.pdf",
        storage_key="uploads/test.pdf",
        mime_type="application/pdf",
    )
    db_session.add(doc)
    db_session.flush()
    return doc


def _create_destination(db_session, company_id: uuid.UUID) -> ExportDestination:
    dest = ExportDestination(
        company_id=company_id,
        type="webhook",
        enabled=True,
        config_json={"url": "http://example.com"},
        created_at=datetime.now(timezone.utc),
    )
    db_session.add(dest)
    db_session.flush()
    return dest


def _create_export_run(db_session, document_id: uuid.UUID, destination_id: uuid.UUID) -> ExportRun:
    run = ExportRun(
        document_id=document_id,
        destination_id=destination_id,
        status="success",
        attempts=1,
        last_error=None,
        payload_hash="hash",
        payload_s3_key="outputs/test.json",
        created_at=datetime.now(timezone.utc),
    )
    db_session.add(run)
    db_session.flush()
    return run


@pytest.mark.xfail(reason="Export run endpoint does not enforce tenant isolation yet.")
def test_export_run_requires_company_header(client, db_session):
    company = _create_company(db_session, "Alpha LLC")
    document = _create_document(db_session, company.id)
    destination = _create_destination(db_session, company.id)
    run = _create_export_run(db_session, document.id, destination.id)
    db_session.commit()

    response = client.get(f"/api/v1/exports/{run.id}")

    assert response.status_code == 401


@pytest.mark.xfail(reason="Export run endpoint does not enforce tenant isolation yet.")
def test_export_run_blocked_for_other_company(client, db_session):
    company_a = _create_company(db_session, "Alpha LLC")
    company_b = _create_company(db_session, "Beta LLC")
    document = _create_document(db_session, company_a.id)
    destination = _create_destination(db_session, company_a.id)
    run = _create_export_run(db_session, document.id, destination.id)
    db_session.commit()

    response = client.get(
        f"/api/v1/exports/{run.id}",
        headers={"X-Company-Id": str(company_b.id)},
    )

    assert response.status_code in (401, 403, 404)
