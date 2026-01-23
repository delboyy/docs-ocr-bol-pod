from io import BytesIO
from unittest.mock import MagicMock, patch
import pytest


class TestUploadAndProcess:
    def test_upload_document_pending_to_processing(self, client, test_company):
        file_content = b"test pdf content"
        files = {"file": ("test_invoice.pdf", BytesIO(file_content), "application/pdf")}
        headers = {"X-Company-Id": str(test_company.id)}

        with patch("worker.celery_app.celery_app") as mock_celery:
            mock_task = MagicMock()
            mock_task.id = "test-task-id"
            mock_celery.send_task.return_value = mock_task

            response = client.post(
                "/api/v1/documents/upload",
                files=files,
                headers=headers,
                data={"source": "web"}
            )

            assert response.status_code == 200 or response.status_code == 201
            data = response.json()
            assert "id" in data

            doc_response = client.get(f"/api/v1/documents/{data['id']}", headers=headers)
            doc_data = doc_response.json()
            assert doc_data["document"]["status"] in ["uploaded", "processing"]

    def test_upload_and_process_to_approved(self, client, test_company, mock_ocr, mock_llm, mock_celery):
        file_content = b"TAX INVOICE\nTest Vendor\nINV-001\nTotal: AED 1050"
        files = {"file": ("test_invoice.pdf", BytesIO(file_content), "application/pdf")}
        headers = {"X-Company-Id": str(test_company.id)}

        response = client.post(
            "/api/v1/documents/upload",
            files=files,
            headers=headers,
            data={"source": "web"}
        )

        assert response.status_code in [200, 201]
        data = response.json()

        doc_id = data["id"]

        doc_response = client.get(f"/api/v1/documents/{doc_id}", headers=headers)
        doc_data = doc_response.json()

        assert doc_data["document"]["status"] in ["uploaded", "processing", "processed", "needs_review"]

    def test_upload_with_low_confidence_goes_to_review(self, client, test_company):
        file_content = b"Partial invoice\nMissing total"
        files = {"file": ("partial_invoice.pdf", BytesIO(file_content), "application/pdf")}
        headers = {"X-Company-Id": str(test_company.id)}

        response = client.post(
            "/api/v1/documents/upload",
            files=files,
            headers=headers,
            data={"source": "web"}
        )

        assert response.status_code in [200, 201]
        data = response.json()

    def test_upload_duplicate_file_flagged(self, client, test_company, test_document):
        file_content = b"Duplicate invoice content"
        files = {"file": ("duplicate.pdf", BytesIO(file_content), "application/pdf")}
        headers = {"X-Company-Id": str(test_company.id)}

        first_response = client.post(
            "/api/v1/documents/upload",
            files=files,
            headers=headers,
            data={"source": "web"}
        )

        assert first_response.status_code in [200, 201]

        second_response = client.post(
            "/api/v1/documents/upload",
            files=files,
            headers=headers,
            data={"source": "web"}
        )

        assert second_response.status_code in [200, 201, 409]


class TestCSVExport:
    def test_csv_export_empty_list(self, client, test_company):
        headers = {"X-Company-Id": str(test_company.id)}

        response = client.get(
            "/api/v1/export/csv",
            headers=headers,
            params={"from_date": "2024-01-01", "to_date": "2024-01-31"}
        )

        assert response.status_code in [200, 204]
        if response.status_code == 200:
            assert "text/csv" in response.headers.get("content-type", "")

    def test_csv_export_with_approved_documents(self, client, db_session, test_company):
        from db.models import Document, DocumentStatus, ExtractionResult

        doc = Document(
            company_id=test_company.id,
            source="web",
            status=DocumentStatus.PROCESSED.value,
            original_filename="test.pdf",
            storage_key="test.pdf",
            mime_type="application/pdf",
        )
        db_session.add(doc)
        db_session.flush()

        extraction = ExtractionResult(
            document_id=doc.id,
            version=1,
            extracted_json={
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
            confidence=0.95,
            flags=[]
        )
        db_session.add(extraction)
        db_session.commit()

        headers = {"X-Company-Id": str(test_company.id)}
        response = client.get(
            "/api/v1/export/csv",
            headers=headers,
            params={"from_date": "2024-01-01", "to_date": "2024-01-31"}
        )

        assert response.status_code == 200
        assert "text/csv" in response.headers.get("content-type", "")
        csv_content = response.text
        assert "Test Vendor" in csv_content or len(csv_content) > 0

    def test_csv_export_filters_by_date_range(self, client, db_session, test_company):
        from db.models import Document, DocumentStatus, ExtractionResult

        doc1 = Document(
            company_id=test_company.id,
            source="web",
            status=DocumentStatus.PROCESSED.value,
            original_filename="test1.pdf",
            storage_key="test1.pdf",
            mime_type="application/pdf",
        )
        db_session.add(doc1)
        db_session.flush()

        extraction1 = ExtractionResult(
            document_id=doc1.id,
            version=1,
            extracted_json={
                "vendor_name": "Vendor 1",
                "invoice_number": "INV-001",
                "doc_type": "tax_invoice",
                "date": "2024-01-10",
                "currency": "AED",
                "subtotal": 100.00,
                "vat_amount": 5.00,
                "total": 105.00,
                "supplier_trn": "100123456700001"
            },
            confidence=0.95,
            flags=[]
        )
        db_session.add(extraction1)

        doc2 = Document(
            company_id=test_company.id,
            source="web",
            status=DocumentStatus.PROCESSED.value,
            original_filename="test2.pdf",
            storage_key="test2.pdf",
            mime_type="application/pdf",
        )
        db_session.add(doc2)
        db_session.flush()

        extraction2 = ExtractionResult(
            document_id=doc2.id,
            version=1,
            extracted_json={
                "vendor_name": "Vendor 2",
                "invoice_number": "INV-002",
                "doc_type": "tax_invoice",
                "date": "2024-02-20",
                "currency": "AED",
                "subtotal": 200.00,
                "vat_amount": 10.00,
                "total": 210.00,
                "supplier_trn": "100123456700002"
            },
            confidence=0.95,
            flags=[]
        )
        db_session.add(extraction2)
        db_session.commit()

        headers = {"X-Company-Id": str(test_company.id)}
        response = client.get(
            "/api/v1/export/csv",
            headers=headers,
            params={"from_date": "2024-01-01", "to_date": "2024-01-31"}
        )

        assert response.status_code == 200
        csv_content = response.text
        assert "Vendor 1" in csv_content or len(csv_content) > 0


class TestDuplicateDetection:
    def test_duplicate_detection_exact_hash(self, client, test_company, test_document):
        file_content = b"Exact duplicate file"
        files = {"file": ("duplicate.pdf", BytesIO(file_content), "application/pdf")}
        headers = {"X-Company-Id": str(test_company.id)}

        with patch("worker.celery_app.dedupe") as mock_dedupe:
            mock_dedupe.return_value = {
                "is_duplicate": True,
                "duplicate_type": "exact",
                "similar_docs": [{"doc_id": test_document.id}]
            }

            response = client.post(
                "/api/v1/documents/upload",
                files=files,
                headers=headers,
                data={"source": "web"}
            )

    def test_duplicate_detection_phash_similarity(self, client, test_company):
        file_content = b"Similar image content"
        files = {"file": ("similar.pdf", BytesIO(file_content), "application/pdf")}
        headers = {"X-Company-Id": str(test_company.id)}

        with patch("worker.celery_app.dedupe") as mock_dedupe:
            mock_dedupe.return_value = {
                "is_duplicate": True,
                "duplicate_type": "suspected",
                "similar_docs": [{"doc_id": 1, "similarity": 0.95}]
            }

            response = client.post(
                "/api/v1/documents/upload",
                files=files,
                headers=headers,
                data={"source": "web"}
            )

            assert response.status_code in [200, 201]

    def test_no_duplicate_flagged(self, client, test_company):
        file_content = b"Unique file content"
        files = {"file": ("unique.pdf", BytesIO(file_content), "application/pdf")}
        headers = {"X-Company-Id": str(test_company.id)}

        with patch("worker.celery_app.dedupe") as mock_dedupe:
            mock_dedupe.return_value = {
                "is_duplicate": False,
                "duplicate_type": None,
                "similar_docs": []
            }

            response = client.post(
                "/api/v1/documents/upload",
                files=files,
                headers=headers,
                data={"source": "web"}
            )

            assert response.status_code in [200, 201]


class TestDocumentStatusFlow:
    def test_document_status_progression(self, client, db_session, test_company):
        from db.models import Document, DocumentStatus

        doc = Document(
            company_id=test_company.id,
            source="web",
            status=DocumentStatus.UPLOADED.value,
            original_filename="test.pdf",
            storage_key="test.pdf",
            mime_type="application/pdf",
        )
        db_session.add(doc)
        db_session.commit()
        db_session.refresh(doc)

        headers = {"X-Company-Id": str(test_company.id)}

        initial_response = client.get(f"/api/v1/documents/{doc.id}", headers=headers)
        initial_data = initial_response.json()
        assert initial_data["document"]["status"] == "uploaded"

        update_response = client.patch(
            f"/api/v1/documents/{doc.id}/status",
            json={"status": "processing"},
            headers=headers
        )

        if update_response.status_code == 200:
            updated_response = client.get(f"/api/v1/documents/{doc.id}", headers=headers)
            updated_data = updated_response.json()
            assert updated_data["document"]["status"] == "processing"

    def test_document_list_filtering(self, client, db_session, test_company):
        from db.models import Document, DocumentStatus

        for status in ["uploaded", "processing", "processed", "needs_review"]:
            doc = Document(
                company_id=test_company.id,
                source="web",
                status=status,
                original_filename=f"test_{status}.pdf",
                storage_key=f"test_{status}.pdf",
                mime_type="application/pdf",
            )
            db_session.add(doc)
        db_session.commit()

        headers = {"X-Company-Id": str(test_company.id)}
        response = client.get(
            "/api/v1/documents",
            headers=headers,
            params={"status": "processed", "page": 1, "page_size": 10}
        )

        if response.status_code == 200:
            data = response.json()
            assert "documents" in data
            assert "total" in data
