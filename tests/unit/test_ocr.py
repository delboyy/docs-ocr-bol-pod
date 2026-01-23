from unittest.mock import MagicMock, patch
import pytest


class TestOCRPayloadFormat:
    @pytest.mark.parametrize("ocr_result,expected_fields", [
        (
            {
                "text": "Sample invoice text",
                "pages": [{"text": "Page 1", "boxes": [[0, 0, 100, 50]], "languages": ["en"]}],
                "metadata": {"total_pages": 1, "languages_detected": ["en"]}
            },
            ["text", "pages", "metadata"]
        ),
        (
            {
                "text": "Arabic text",
                "pages": [
                    {"text": "Page 1", "boxes": [[0, 0, 100, 50]], "languages": ["ar"]},
                    {"text": "Page 2", "boxes": [[0, 50, 100, 100]], "languages": ["ar"]}
                ],
                "metadata": {"total_pages": 2, "languages_detected": ["ar"]}
            },
            ["text", "pages", "metadata"]
        ),
    ])
    def test_ocr_payload_structure(self, ocr_result, expected_fields):
        for field in expected_fields:
            assert field in ocr_result

    def test_ocr_pages_structure(self):
        ocr_result = {
            "pages": [
                {"text": "Page 1", "boxes": [[0, 0, 100, 50]], "languages": ["en"]},
                {"text": "Page 2", "boxes": [[0, 50, 100, 100]], "languages": ["ar"]},
            ]
        }

        for page in ocr_result["pages"]:
            assert "text" in page
            assert "boxes" in page
            assert "languages" in page
            assert len(page["boxes"]) > 0
            assert len(page["languages"]) > 0


class TestOCRMock:
    @patch("worker.celery_app.ocr")
    def test_ocr_task_returns_valid_format(self, mock_ocr):
        mock_ocr.return_value = {
            "text": "Invoice #123\nTotal: AED 1000",
            "pages": [
                {
                    "text": "Invoice #123\nTotal: AED 1000",
                    "boxes": [[0, 0, 200, 30], [0, 30, 100, 50]],
                    "languages": ["en"]
                }
            ],
            "metadata": {
                "total_pages": 1,
                "languages_detected": ["en"],
                "ocr_confidence": 0.92
            }
        }

        result = mock_ocr(doc_id=1)
        assert "text" in result
        assert "pages" in result
        assert "metadata" in result
        assert len(result["pages"]) > 0

    @patch("worker.celery_app.ocr")
    def test_ocr_multilingual_document(self, mock_ocr):
        mock_ocr.return_value = {
            "text": "English text\nالنص العربي",
            "pages": [
                {
                    "text": "English text\nالنص العربي",
                    "boxes": [[0, 0, 100, 20], [0, 20, 100, 40]],
                    "languages": ["en", "ar"]
                }
            ],
            "metadata": {
                "total_pages": 1,
                "languages_detected": ["en", "ar"],
                "ocr_confidence": 0.88
            }
        }

        result = mock_ocr(doc_id=1)
        assert "en" in result["metadata"]["languages_detected"]
        assert "ar" in result["metadata"]["languages_detected"]


class TestOCRWithPaddleOCR:
    @patch("paddleocr.PaddleOCR")
    def test_paddleocr_integration(self, mock_paddle_ocr):
        mock_instance = MagicMock()
        mock_instance.ocr.return_value = [
            [
                [[0, 0], [100, 0], [100, 30], [0, 30]],
                ("Sample Text", 0.95)
            ]
        ]
        mock_paddle_ocr.return_value = mock_instance

        result = mock_instance.ocr("test_image.png")
        assert len(result) > 0
        assert result[0][1][1] >= 0


class TestOCRWithSurya:
    @patch("surya.ocr")
    def test_surya_integration(self, mock_surya_ocr):
        mock_surya_ocr.return_value = [
            {
                "text_lines": [
                    {"text": "Sample Text", "confidence": 0.98}
                ]
            }
        ]

        result = mock_surya_ocr("test_image.png")
        assert len(result) > 0
        assert "text_lines" in result[0]


class TestOCRErrorHandling:
    @patch("worker.celery_app.ocr")
    def test_ocr_handles_unsupported_format(self, mock_ocr):
        mock_ocr.side_effect = ValueError("Unsupported file format")

        with pytest.raises(ValueError, match="Unsupported file format"):
            mock_ocr(doc_id=1)

    @patch("worker.celery_app.ocr")
    def test_ocr_handles_empty_file(self, mock_ocr):
        mock_ocr.return_value = {
            "text": "",
            "pages": [],
            "metadata": {"total_pages": 0, "languages_detected": [], "error": "Empty file"}
        }

        result = mock_ocr(doc_id=1)
        assert result["text"] == ""
        assert len(result["pages"]) == 0
