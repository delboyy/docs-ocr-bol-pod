import json

import pytest

from worker.tasks.extract import llm_extract


class DummyProvider:
    def __init__(self, response: str) -> None:
        self.response = response

    def call(self, messages: list, **kwargs) -> str:
        return self.response


@pytest.mark.xfail(reason="LLM extraction returns date objects that are not JSON-serializable yet.")
def test_llm_extract_json_serializable(monkeypatch):
    response = json.dumps(
        {
            "vendor_name": "Test Vendor",
            "invoice_number": "INV-001",
            "doc_type": "tax_invoice",
            "date": "2024-01-15",
            "currency": "AED",
            "subtotal": 100.0,
            "vat_amount": 5.0,
            "total": 105.0,
            "supplier_trn": "100123456700003",
        }
    )

    provider = DummyProvider(response)
    monkeypatch.setattr("worker.tasks.extract.is_llm_configured", lambda: True)
    monkeypatch.setattr("worker.tasks.extract.get_llm_provider", lambda _: provider)

    ocr_payload = {
        "text": "Invoice text",
        "tables": [],
        "company_id": "test-company",
        "source": "web",
    }

    result = llm_extract("doc-123", ocr_payload)

    # Should be JSON-serializable for storage and exports.
    json.dumps(result["extracted_fields"])
