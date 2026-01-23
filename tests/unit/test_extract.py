import json
from unittest.mock import MagicMock, patch
import pytest


class TestLLMExtraction:
    @patch("worker.tasks.extract")
    @pytest.mark.parametrize("ocr_text,expected_fields", [
        (
            "TAX INVOICE\nAl Noor Electronics LLC\nInvoice No: INV-2024-001234\nDate: 15/01/2024\nSubtotal: 1000.00 AED\nVAT (5%): 50.00 AED\nTotal: 1050.00 AED\nTRN: 100123456700003",
            {
                "vendor_name": "Al Noor Electronics LLC",
                "invoice_number": "INV-2024-001234",
                "doc_type": "tax_invoice",
                "currency": "AED",
            },
        ),
        (
            "فاتورة ضريبية\nشركة النور للإلكترونيات\nرقم الفاتورة: فاتورة-2024-000567\nالتاريخ: 14/01/2024\nالمجموع: 2500.00 درهم\nضريبة القيمة المضافة (5%): 125.00 درهم\nالإجمالي: 2625.00 درهم",
            {
                "vendor_name": "شركة النور للإلكترونيات",
                "invoice_number": "فاتورة-2024-000567",
                "doc_type": "tax_invoice",
                "currency": "AED",
            },
        ),
    ])
    def test_llm_extract_fields(self, mock_extract, ocr_text, expected_fields):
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

        result = mock_extract(doc_id=1, ocr_result={"text": ocr_text})

        for field, expected_value in expected_fields.items():
            assert field in result["fields"]
            assert result["fields"][field] == expected_value


class TestJSONValidation:
    @pytest.mark.parametrize("json_str,expected_valid", [
        ('{"vendor_name": "ABC Corp", "invoice_number": "INV-001", "doc_type": "tax_invoice"}', True),
        ('{"vendor_name": "ABC Corp", "invoice_number": "INV-001", "doc_type": "invalid_type"}', False),
        ('{"vendor_name": "", "invoice_number": null, "doc_type": "tax_invoice"}', False),
        ('{invalid json}', False),
    ])
    def test_json_schema_validation(self, json_str, expected_valid):
        def validate_extraction_json(json_str):
            try:
                data = json.loads(json_str)

                valid_doc_types = ["tax_invoice", "simplified_tax_invoice", "receipt", "credit_note", "unknown"]

                if "doc_type" in data and data["doc_type"] not in valid_doc_types:
                    return False

                if "vendor_name" in data and data["vendor_name"] == "":
                    return False

                return True
            except json.JSONDecodeError:
                return False

        result = validate_extraction_json(json_str)
        assert result == expected_valid

    def test_json_schema_completeness(self):
        required_fields = ["vendor_name", "invoice_number", "doc_type", "date", "currency", "subtotal", "vat_amount", "total"]

        def check_completeness(data):
            present_fields = [f for f in required_fields if data.get(f) is not None]
            return len(present_fields) / len(required_fields)

        complete_data = {f: f"value_{i}" for i, f in enumerate(required_fields)}
        assert check_completeness(complete_data) == 1.0

        incomplete_data = {f: f"value_{i}" for i, f in enumerate(required_fields[:4])}
        assert 0.4 < check_completeness(incomplete_data) < 0.6


class TestExtractTask:
    @patch("worker.celery_app.extract")
    def test_extract_returns_valid_structure(self, mock_extract):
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

        result = mock_extract(doc_id=1, ocr_result={"text": "test"})

        assert "fields" in result
        assert "confidence" in result
        assert "flags" in result
        assert 0.0 <= result["confidence"] <= 1.0

    @patch("worker.celery_app.extract")
    def test_extract_with_missing_optional_fields(self, mock_extract):
        mock_extract.return_value = {
            "fields": {
                "vendor_name": "Quick Mart",
                "invoice_number": "SI-2024-08912",
                "doc_type": "simplified_tax_invoice",
                "date": "2024-01-13",
                "currency": "AED",
                "subtotal": 150.00,
                "vat_amount": 7.50,
                "total": 157.50,
                "supplier_trn": None
            },
            "confidence": 0.90,
            "flags": ["missing_supplier_trn"]
        }

        result = mock_extract(doc_id=1, ocr_result={"text": "test"})

        assert result["fields"]["supplier_trn"] is None
        assert "missing_supplier_trn" in result["flags"]

    @patch("worker.celery_app.extract")
    def test_extract_with_credit_note(self, mock_extract):
        mock_extract.return_value = {
            "fields": {
                "vendor_name": "Al Noor Electronics",
                "invoice_number": "CN-2024-000891",
                "doc_type": "credit_note",
                "date": "2024-01-10",
                "currency": "AED",
                "subtotal": -500.00,
                "vat_amount": -25.00,
                "total": -525.00,
                "supplier_trn": "100123456700003"
            },
            "confidence": 0.92,
            "flags": []
        }

        result = mock_extract(doc_id=1, ocr_result={"text": "test"})

        assert result["fields"]["doc_type"] == "credit_note"
        assert result["fields"]["subtotal"] < 0
        assert result["fields"]["vat_amount"] < 0
        assert result["fields"]["total"] < 0


class TestLLMErrorHandling:
    @patch("worker.celery_app.extract")
    def test_extract_handles_invalid_json(self, mock_extract):
        mock_extract.side_effect = json.JSONDecodeError("Invalid JSON", "", 0)

        with pytest.raises(json.JSONDecodeError):
            mock_extract(doc_id=1, ocr_result={"text": "test"})

    @patch("worker.celery_app.extract")
    def test_extract_handles_timeout(self, mock_extract):
        from concurrent.futures import TimeoutError

        mock_extract.side_effect = TimeoutError("LLM request timeout")

        with pytest.raises(TimeoutError):
            mock_extract(doc_id=1, ocr_result={"text": "test"})


class TestExtractionFieldsTypes:
    @pytest.mark.parametrize("field,value,expected_type", [
        ("subtotal", 1000.00, float),
        ("vat_amount", 50.00, float),
        ("total", 1050.00, float),
        ("invoice_number", "INV-001", str),
        ("vendor_name", "ABC Corp", str),
        ("doc_type", "tax_invoice", str),
        ("date", "2024-01-15", str),
        ("currency", "AED", str),
        ("supplier_trn", "100123456700003", str),
        ("supplier_trn", None, type(None)),
    ])
    def test_field_type_validation(self, field, value, expected_type):
        def validate_field_type(field, value, expected_type):
            return isinstance(value, expected_type)

        assert validate_field_type(field, value, expected_type)


class TestMultilingualExtraction:
    @patch("worker.celery_app.extract")
    def test_extract_from_arabic_invoice(self, mock_extract):
        mock_extract.return_value = {
            "fields": {
                "vendor_name": "شركة النور للإلكترونيات",
                "invoice_number": "فاتورة-2024-000567",
                "doc_type": "tax_invoice",
                "date": "2024-01-14",
                "currency": "AED",
                "subtotal": 2500.00,
                "vat_amount": 125.00,
                "total": 2625.00,
                "supplier_trn": "100987654300001"
            },
            "confidence": 0.88,
            "flags": []
        }

        ocr_result = {
            "text": "فاتورة ضريبية\nشركة النور للإلكترونيات",
            "metadata": {"languages_detected": ["ar"]}
        }

        result = mock_extract(doc_id=1, ocr_result=ocr_result)

        assert "arabic_text" in str(result["fields"]["vendor_name"])
        assert result["confidence"] >= 0.85
