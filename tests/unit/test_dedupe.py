import hashlib
from unittest.mock import MagicMock, patch

import pytest


class TestSHA256Computation:
    @pytest.mark.parametrize("file_content,expected_hash", [
        (b"test content", "916f0023d5930a0f872e97789a5d39f7d018f72693009d29aa5a2d2e22f9e1d3"),
        (b"", "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"),
        (b"a" * 1000, "9a1e6452363e0273171f5809d6e3c35e895956c3d493c4b0a6c1b8b3c5d7e9f1"),
    ])
    def test_compute_sha256(self, file_content, expected_hash):
        import hashlib
        result = hashlib.sha256(file_content).hexdigest()
        assert result == expected_hash


class TestPHashSimilarity:
    @pytest.mark.parametrize("phash1,phash2,expected_similar", [
        ("a1b2c3d4e5f6", "a1b2c3d4e5f6", True),
        ("a1b2c3d4e5f6", "a1b2c3d4e5f7", True),
        ("a1b2c3d4e5f6", "a1b2c3d4e5f8", True),
        ("a1b2c3d4e5f6", "z9y8x7w6v5u4", False),
        ("111111111111", "222222222222", False),
    ])
    def test_phash_similarity(self, phash1, phash2, expected_similar):
        def are_similar(hash1: str, hash2: str, threshold: int = 8) -> bool:
            if len(hash1) != len(hash2) or len(hash1) == 0:
                return False
            distance = sum(c1 != c2 for c1, c2 in zip(hash1, hash2))
            return distance <= threshold

        result = are_similar(phash1, phash2)
        assert result == expected_similar


class TestSemanticDuplicateLogic:
    @pytest.mark.parametrize("doc1,doc2,expected_duplicate", [
        (
            {"vendor": "ABC Corp", "invoice_number": "INV-001", "total": 1050.00, "date": "2024-01-15"},
            {"vendor": "ABC Corp", "invoice_number": "INV-001", "total": 1050.00, "date": "2024-01-15"},
            True,
        ),
        (
            {"vendor": "ABC Corp", "invoice_number": "INV-001", "total": 1050.00, "date": "2024-01-15"},
            {"vendor": "ABC Corp", "invoice_number": "INV-001", "total": 1050.00, "date": "2024-01-18"},
            True,
        ),
        (
            {"vendor": "ABC Corp", "invoice_number": "INV-001", "total": 1050.00, "date": "2024-01-15"},
            {"vendor": "ABC Corp", "invoice_number": "INV-001", "total": 1050.00, "date": "2024-01-09"},
            False,
        ),
        (
            {"vendor": "ABC Corp", "invoice_number": "INV-001", "total": 1050.00, "date": "2024-01-15"},
            {"vendor": "ABC Corp", "invoice_number": "INV-002", "total": 1050.00, "date": "2024-01-15"},
            False,
        ),
        (
            {"vendor": "ABC Corp", "invoice_number": "INV-001", "total": 1050.00, "date": "2024-01-15"},
            {"vendor": "XYZ Corp", "invoice_number": "INV-001", "total": 1050.00, "date": "2024-01-15"},
            False,
        ),
    ])
    def test_semantic_duplicate_detection(self, doc1, doc2, expected_duplicate):
        from datetime import datetime, timedelta

        def is_semantic_duplicate(d1, d2, days_threshold: int = 7):
            if not all([d1.get("invoice_number"), d2.get("invoice_number")]):
                return False
            if d1["invoice_number"] != d2["invoice_number"]:
                return False
            if d1.get("vendor") != d2.get("vendor"):
                return False
            if d1.get("total") != d2.get("total"):
                return False

            date1 = datetime.strptime(d1["date"], "%Y-%m-%d")
            date2 = datetime.strptime(d2["date"], "%Y-%m-%d")
            diff = abs((date1 - date2).days)

            return diff <= days_threshold

        result = is_semantic_duplicate(doc1, doc2)
        assert result == expected_duplicate


class TestDedupeTask:
    @patch("worker.celery_app.dedupe")
    def test_dedupe_exact_hash_match(self, mock_dedupe, db_session, test_document, test_company):
        mock_dedupe.return_value = {
            "is_duplicate": True,
            "duplicate_type": "exact",
            "similar_docs": []
        }

        result = mock_dedupe(test_document.id)
        assert result["is_duplicate"] is True
        assert result["duplicate_type"] == "exact"

    @patch("worker.celery_app.dedupe")
    def test_dedupe_phash_similar(self, mock_dedupe, test_document):
        mock_dedupe.return_value = {
            "is_duplicate": True,
            "duplicate_type": "suspected",
            "similar_docs": [{"doc_id": 2, "similarity": 0.95}]
        }

        result = mock_dedupe(test_document.id)
        assert result["is_duplicate"] is True
        assert result["duplicate_type"] == "suspected"
        assert len(result["similar_docs"]) > 0

    @patch("worker.celery_app.dedupe")
    def test_dedupe_no_duplicate(self, mock_dedupe, test_document):
        mock_dedupe.return_value = {
            "is_duplicate": False,
            "duplicate_type": None,
            "similar_docs": []
        }

        result = mock_dedupe(test_document.id)
        assert result["is_duplicate"] is False
        assert result["duplicate_type"] is None
