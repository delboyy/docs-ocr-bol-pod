import pytest
import asyncio
import httpx
from pathlib import Path
import uuid

BASE_URL = "http://localhost:8000/api/v1"
TEST_COMPANY_ID = "00000000-0000-0000-0000-000000000001"
FIXTURES_DIR = Path(__file__).parent.parent / "fixtures"


@pytest.mark.asyncio
async def test_smoke_pipeline():
    headers = {"X-Company-Id": TEST_COMPANY_ID}

    async with httpx.AsyncClient() as client:
        receipt_path = FIXTURES_DIR / "sample_receipt_simple.png"
        assert receipt_path.exists(), "Fixture file not found"

        with open(receipt_path, "rb") as f:
            upload_response = await client.post(
                f"{BASE_URL}/documents/upload",
                files={"file": ("sample_receipt_simple.png", f, "image/png")},
                headers=headers,
            )
        assert upload_response.status_code in (200, 201), f"Upload failed: {upload_response.text}"
        upload_data = upload_response.json()
        document_id = upload_data["id"]
        assert document_id, "Document ID not returned"

        for i in range(30):
            status_response = await client.get(
                f"{BASE_URL}/documents/{document_id}", headers=headers
            )
            assert status_response.status_code == 200
            status_data = status_response.json()
            status = status_data.get("document", {}).get("status")
            if status not in ("processing", "uploaded"):
                break
            await asyncio.sleep(2)
        else:
            pytest.fail("Document did not finish processing within 60 seconds")

        assert status in ("processed", "needs_review", "failed", "duplicate"), f"Unexpected status: {status}"
        extraction = status_data.get("extraction")
        assert extraction is not None, "No extraction data found"
        extracted_json = extraction.get("approved_json") or extraction.get("extracted_json") or {}
        assert extracted_json.get("vendor_name") is not None, "Missing vendor_name in extraction"
        assert extracted_json.get("total") is not None, "Missing total in extraction"

        csv_response = await client.get(
            f"{BASE_URL}/export/csv", headers=headers
        )
        assert csv_response.status_code == 200
        csv_content = csv_response.text
        assert "vendor_name" in csv_content.lower() or csv_content, "CSV response empty"
        if status == "processed":
            assert csv_content, "CSV should contain processed documents"
