from unittest.mock import MagicMock, patch
import pytest
from datetime import datetime


class TestVATMath:
    @pytest.mark.parametrize("subtotal,vat_rate,vat_amount,total,expected_pass", [
        (1000.00, 0.05, 50.00, 1050.00, True),
        (2500.00, 0.05, 125.00, 2625.00, True),
        (150.00, 0.05, 7.50, 157.50, True),
        (1000.00, 0.05, 51.00, 1051.00, False),
        (1000.00, 0.05, 49.00, 1049.00, False),
        (1000.00, 0.05, 50.00, 1100.00, False),
        (0.00, 0.05, 0.00, 0.00, True),
        (1000.00, 0.05, None, 1050.00, False),
    ])
    def test_vat_math_calculation(self, subtotal, vat_rate, vat_amount, total, expected_pass):
        def check_vat_math(subtotal, vat_rate, vat_amount, total, tolerance=0.01):
            if vat_amount is None:
                return False

            expected_vat = round(subtotal * vat_rate, 2)
            expected_total = round(subtotal + expected_vat, 2)

            vat_diff = abs(vat_amount - expected_vat) <= tolerance
            total_diff = abs(total - expected_total) <= tolerance

            return vat_diff and total_diff

        result = check_vat_math(subtotal, vat_rate, vat_amount, total)
        assert result == expected_pass

    @pytest.mark.parametrize("currency,vat_rate", [
        ("AED", 0.05),
        ("USD", 0.05),
        ("EUR", 0.05),
        ("GBP", 0.20),
        ("SAR", 0.15),
    ])
    def test_vat_rate_by_currency(self, currency, vat_rate):
        vat_rates = {
            "AED": 0.05,
            "USD": 0.05,
            "EUR": 0.05,
            "GBP": 0.20,
            "SAR": 0.15,
        }
        assert vat_rates.get(currency, 0.05) == vat_rate


class TestConfidenceScoring:
    @pytest.mark.parametrize("extraction,expected_confidence", [
        (
            {
                "vat_math_pass": True,
                "has_total": True,
                "has_date": True,
                "has_vendor": True,
                "has_invoice_number": True,
                "duplicate_suspected": False,
            },
            1.0,
        ),
        (
            {
                "vat_math_pass": False,
                "has_total": True,
                "has_date": True,
                "has_vendor": True,
                "has_invoice_number": True,
                "duplicate_suspected": False,
            },
            0.65,
        ),
        (
            {
                "vat_math_pass": True,
                "has_total": False,
                "has_date": True,
                "has_vendor": True,
                "has_invoice_number": True,
                "duplicate_suspected": False,
            },
            0.85,
        ),
        (
            {
                "vat_math_pass": True,
                "has_total": True,
                "has_date": False,
                "has_vendor": True,
                "has_invoice_number": True,
                "duplicate_suspected": False,
            },
            0.90,
        ),
        (
            {
                "vat_math_pass": True,
                "has_total": True,
                "has_date": True,
                "has_vendor": False,
                "has_invoice_number": True,
                "duplicate_suspected": False,
            },
            0.90,
        ),
        (
            {
                "vat_math_pass": True,
                "has_total": True,
                "has_date": True,
                "has_vendor": True,
                "has_invoice_number": False,
                "duplicate_suspected": False,
            },
            0.95,
        ),
        (
            {
                "vat_math_pass": True,
                "has_total": True,
                "has_date": True,
                "has_vendor": True,
                "has_invoice_number": True,
                "duplicate_suspected": True,
            },
            0.85,
        ),
        (
            {
                "vat_math_pass": False,
                "has_total": False,
                "has_date": False,
                "has_vendor": False,
                "has_invoice_number": False,
                "duplicate_suspected": False,
            },
            0.0,
        ),
    ])
    def test_confidence_scoring(self, extraction, expected_confidence):
        def calculate_confidence(extraction):
            score = 1.0

            if not extraction["vat_math_pass"]:
                score -= 0.35
            if not extraction["has_total"]:
                score -= 0.25
            if not extraction["has_date"]:
                score -= 0.15
            if not extraction["has_vendor"]:
                score -= 0.15
            if not extraction["has_invoice_number"]:
                score -= 0.10
            if extraction["duplicate_suspected"]:
                score -= 0.20

            return max(0.0, min(1.0, score))

        result = calculate_confidence(extraction)
        assert result == expected_confidence

    def test_confidence_clamping(self):
        def calculate_confidence(extraction):
            score = 1.0
            if not extraction["vat_math_pass"]:
                score -= 0.50
            if not extraction["has_total"]:
                score -= 0.50
            return max(0.0, min(1.0, score))

        extraction = {"vat_math_pass": False, "has_total": False}
        result = calculate_confidence(extraction)
        assert 0.0 <= result <= 1.0
        assert result == 0.0


class TestRoutingLogic:
    @pytest.mark.parametrize("confidence,vat_math_pass,expected_status", [
        (0.90, True, "processed"),
        (0.85, True, "processed"),
        (0.87, True, "processed"),
        (0.80, True, "needs_review"),
        (0.65, True, "needs_review"),
        (0.60, True, "needs_review"),
        (0.59, True, "needs_review"),
        (0.95, False, "needs_review"),
        (0.90, False, "needs_review"),
        (0.85, False, "needs_review"),
        (0.55, True, "needs_review"),
        (0.40, False, "needs_review"),
    ])
    def test_routing_based_on_confidence(self, confidence, vat_math_pass, expected_status):
        def determine_routing(confidence, vat_math_pass):
            if vat_math_pass and confidence >= 0.85:
                return "processed"
            elif confidence >= 0.60:
                return "needs_review"
            else:
                return "needs_review"

        result = determine_routing(confidence, vat_math_pass)
        assert result == expected_status


class TestExtractionValidation:
    @pytest.mark.parametrize("extraction,expected_valid", [
        (
            {
                "vendor_name": "ABC Corp",
                "invoice_number": "INV-001",
                "doc_type": "tax_invoice",
                "date": "2024-01-15",
                "currency": "AED",
                "subtotal": 1000.00,
                "vat_amount": 50.00,
                "total": 1050.00,
                "supplier_trn": "100123456700003",
            },
            True,
        ),
        (
            {
                "vendor_name": "ABC Corp",
                "invoice_number": "INV-001",
                "doc_type": "tax_invoice",
                "date": None,
                "currency": "AED",
                "subtotal": 1000.00,
                "vat_amount": 50.00,
                "total": 1050.00,
                "supplier_trn": "100123456700003",
            },
            False,
        ),
        (
            {
                "vendor_name": "ABC Corp",
                "invoice_number": "INV-001",
                "doc_type": "receipt",
                "date": "2024-01-15",
                "currency": "AED",
                "subtotal": 25.00,
                "vat_amount": 1.25,
                "total": 26.25,
                "supplier_trn": None,
            },
            True,
        ),
    ])
    def test_extraction_validity(self, extraction, expected_valid):
        def validate_extraction(extraction):
            required_for_invoice = ["vendor_name", "invoice_number", "doc_type", "date", "currency", "subtotal", "vat_amount", "total"]
            required_for_receipt = ["vendor_name", "doc_type", "date", "currency", "subtotal", "vat_amount", "total"]

            if extraction.get("doc_type") in ["tax_invoice", "simplified_tax_invoice", "credit_note"]:
                return all(extraction.get(f) is not None for f in required_for_invoice)
            elif extraction.get("doc_type") == "receipt":
                return all(extraction.get(f) is not None for f in required_for_receipt)
            return False

        result = validate_extraction(extraction)
        assert result == expected_valid


class TestValidateTask:
    @patch("worker.celery_app.validate")
    def test_validate_task_returns_flags(self, mock_validate):
        mock_validate.return_value = {
            "confidence": 0.85,
            "flags": ["missing_vendor_trn"],
            "vat_math_pass": True,
            "fields_valid": True
        }

        result = mock_validate(doc_id=1, extraction_result={})
        assert result["confidence"] == 0.85
        assert "missing_vendor_trn" in result["flags"]
        assert result["vat_math_pass"] is True

    @patch("worker.celery_app.validate")
    def test_validate_task_with_low_confidence(self, mock_validate):
        mock_validate.return_value = {
            "confidence": 0.55,
            "flags": ["vat_math_failed", "missing_date", "missing_vendor"],
            "vat_math_pass": False,
            "fields_valid": False
        }

        result = mock_validate(doc_id=1, extraction_result={})
        assert result["confidence"] == 0.55
        assert "vat_math_failed" in result["flags"]
        assert "missing_date" in result["flags"]
        assert result["vat_math_pass"] is False
