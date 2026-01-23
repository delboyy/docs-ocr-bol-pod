import json
import os
from datetime import datetime, date
from pathlib import Path
from typing import Generator
from unittest.mock import MagicMock, patch

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from api.main import app
from db.models import Base, Company, Document, ExtractionResult, DocumentStatus, DocumentSource
from api.config import settings
import api.dependencies


TEST_DATABASE_URL = "sqlite:///:memory:"


@pytest.fixture(scope="function")
def db_engine():
    engine = create_engine(TEST_DATABASE_URL, connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=engine)
    yield engine
    Base.metadata.drop_all(bind=engine)


@pytest.fixture(scope="function")
def db_session(db_engine) -> Generator[Session, None, None]:
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=db_engine)
    session = TestingSessionLocal()
    try:
        yield session
    finally:
        session.rollback()
        session.close()


@pytest.fixture
def client(db_session: Session) -> Generator[TestClient, None, None]:
    def override_get_db():
        try:
            yield db_session
        finally:
            pass

    def override_get_storage():
        mock_s3 = MagicMock()
        mock_s3.upload_fileobj.return_value = None
        mock_s3.generate_presigned_url.return_value = "http://localhost:9000/test/file.pdf"
        return mock_s3

    app.dependency_overrides[api.dependencies.get_db] = override_get_db
    app.dependency_overrides[api.dependencies.get_storage] = override_get_storage

    with TestClient(app) as test_client:
        yield test_client

    app.dependency_overrides.clear()


@pytest.fixture
def mock_storage():
    mock_s3 = MagicMock()
    mock_s3.upload_fileobj.return_value = None
    mock_s3.generate_presigned_url.return_value = "http://localhost:9000/test/file.pdf"
    mock_s3.get_object.return_value = {
        "Body": MagicMock(read=lambda: b"test file content")
    }
    return mock_s3


@pytest.fixture
def mock_celery():
    with patch("worker.celery_app.celery_app") as mock_app:
        mock_task = MagicMock()
        mock_task.apply_async.return_value.id = "test-task-id"
        mock_app.send_task.return_value = mock_task

        def mock_process_document_sync(doc_id: int) -> dict:
            return {"status": "success", "doc_id": doc_id}

        mock_app.tasks = {
            "worker.process_document": MagicMock(apply=mock_process_document_sync)
        }
        yield mock_app


@pytest.fixture
def mock_llm():
    with patch("worker.tasks.extract") as mock_extract:
        mock_extract.return_value = {
            "fields": {
                "vendor_name": "Test Vendor",
                "invoice_number": "INV-001",
                "doc_type": "tax_invoice",
                "date": "2024-01-15",
                "currency": "AED",
                "subtotal": 1000.00,
                "vat_amount": 50.00,
                "total": 1050.00,
                "supplier_trn": "100123456700003"
            },
            "confidence": 0.95,
            "flags": []
        }
        yield mock_extract


@pytest.fixture
def mock_ocr():
    with patch("worker.tasks.ocr") as mock_ocr_func:
        mock_ocr_func.return_value = {
            "text": "Sample invoice text",
            "pages": [
                {
                    "text": "Sample invoice text page 1",
                    "boxes": [[0, 0, 100, 50]],
                    "languages": ["en"]
                }
            ],
            "metadata": {
                "total_pages": 1,
                "languages_detected": ["en"]
            }
        }
        yield mock_ocr_func


@pytest.fixture
def test_company(db_session: Session) -> Company:
    company = Company(name="Test Company")
    db_session.add(company)
    db_session.commit()
    db_session.refresh(company)
    return company


@pytest.fixture
def test_document(db_session: Session, test_company: Company) -> Document:
    doc = Document(
        company_id=test_company.id,
        source=DocumentSource.WEB.value,
        original_filename="sample.pdf",
        storage_key="test/sample.pdf",
        mime_type="application/pdf",
        status=DocumentStatus.UPLOADED.value,
        sha256="abc123def456",
        phash="phash123"
    )
    db_session.add(doc)
    db_session.commit()
    db_session.refresh(doc)
    return doc


@pytest.fixture
def golden_outputs():
    fixtures_path = Path(__file__).parent / "fixtures" / "golden_outputs.json"
    if fixtures_path.exists():
        with open(fixtures_path) as f:
            return json.load(f)
    return {}


@pytest.fixture
def sample_file_path():
    fixtures_path = Path(__file__).parent / "fixtures"
    return fixtures_path
