import os
import tempfile
from pathlib import Path

from worker.celery_app import celery_app
from worker.config import settings
from worker.extractors import get_extractor


def _is_text_input(mime_type: str | None, storage_key: str) -> bool:
    if mime_type and mime_type.startswith("text/"):
        return True
    suffix = Path(storage_key).suffix.lower()
    return suffix in {".txt", ".md"}
from storage import get_storage_client


@celery_app.task(name="worker.tasks.ocr.ocr_document")
def ocr_document(
    doc_id: str,
    storage_key: str,
    mime_type: str | None = None,
    local_path: str | None = None,
) -> dict:
    extractor = get_extractor()
    storage_client = get_storage_client()

    try:
        if _is_text_input(mime_type, storage_key):
            if local_path:
                text_path = local_path
            elif settings.STORAGE_BACKEND.lower() == "local":
                text_path = os.path.join(settings.STORAGE_LOCAL_PATH, storage_key.lstrip("/"))
            else:
                suffix = Path(storage_key).suffix or ""
                with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp_file:
                    text_path = tmp_file.name
                storage_client.download_file_to_path(storage_key, text_path)
            try:
                with open(text_path, "r", encoding="utf-8", errors="ignore") as handle:
                    text = handle.read()
            finally:
                if local_path is None and settings.STORAGE_BACKEND.lower() != "local":
                    try:
                        os.unlink(text_path)
                    except FileNotFoundError:
                        pass
            return {
                "text": text,
                "markdown": text if text else None,
                "tables": [],
                "meta": {"doc_type": "text"},
                "backend": settings.EXTRACTOR_BACKEND,
            }

        if local_path:
            result = extractor(local_path, mime_type=mime_type)
        elif settings.STORAGE_BACKEND.lower() == "local":
            local_path = os.path.join(settings.STORAGE_LOCAL_PATH, storage_key.lstrip("/"))
            result = extractor(local_path, mime_type=mime_type)
        else:
            suffix = Path(storage_key).suffix or ""
            with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp_file:
                tmp_path = tmp_file.name
            try:
                storage_client.download_file_to_path(storage_key, tmp_path)
                result = extractor(tmp_path, mime_type=mime_type)
            finally:
                try:
                    os.unlink(tmp_path)
                except FileNotFoundError:
                    pass

        payload = result.model_dump()
        payload["backend"] = settings.EXTRACTOR_BACKEND
        return payload
    except Exception as e:
        return {
            "text": "",
            "markdown": None,
            "tables": [],
            "meta": {"error": str(e)},
            "backend": settings.EXTRACTOR_BACKEND,
        }
