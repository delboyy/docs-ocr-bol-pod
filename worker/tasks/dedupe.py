import hashlib
import tempfile
from pathlib import Path
import uuid as uuid_module

from PIL import Image
from imagehash import average_hash

from db.engine import SessionLocal
from db.models import Document

from worker.celery_app import celery_app
from storage import get_storage_client


def compute_sha256(file_bytes: bytes) -> str:
    return hashlib.sha256(file_bytes).hexdigest()


def compute_phash(image_path: str) -> str:
    image = Image.open(image_path)
    return str(average_hash(image))


def phash_distance(hash1: str, hash2: str) -> int:
    h1_obj = average_hash.fromhex(hash1)
    h2_obj = average_hash.fromhex(hash2)
    return abs(h1_obj - h2_obj)


def _dedupe_document(doc_id: str, local_path: str, session, file_ext: str | None = None) -> dict:
    with open(local_path, "rb") as f:
        file_bytes = f.read()
    sha256_hash = compute_sha256(file_bytes)

    document = session.query(Document).filter(Document.id == uuid_module.UUID(doc_id)).first()
    if document:
        document.sha256 = sha256_hash
        session.flush()

    existing_exact = session.query(Document).filter(
        Document.sha256 == sha256_hash,
        Document.id != uuid_module.UUID(doc_id)
    ).first()

    if existing_exact:
        return {"duplicate_confirmed": True, "duplicate_suspected": False, "existing_doc_id": str(existing_exact.id), "confidence": None}

    ext = (file_ext or Path(local_path).suffix).lower()
    if ext in (".jpg", ".jpeg", ".png", ".heic"):
        try:
            phash = compute_phash(local_path)

            if document:
                document.phash = phash
                session.flush()

            existing_docs = session.query(Document).filter(
                Document.phash.isnot(None),
                Document.id != uuid_module.UUID(doc_id)
            ).all()

            for existing_doc in existing_docs:
                if existing_doc.phash:
                    distance = phash_distance(phash, existing_doc.phash)
                    if distance < 5:
                        confidence = max(0.0, 1.0 - (distance / 10))
                        return {"duplicate_confirmed": False, "duplicate_suspected": True, "existing_doc_id": str(existing_doc.id), "confidence": confidence}
        except Exception:
            pass
    return {"duplicate_confirmed": False, "duplicate_suspected": False, "existing_doc_id": None, "confidence": None}


@celery_app.task(name="worker.tasks.dedupe.dedupe_document")
def dedupe_document(doc_id: str, storage_key: str) -> dict:
    storage_client = get_storage_client()
    with SessionLocal() as session:
        try:
            suffix = Path(storage_key).suffix or ""
            with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp_file:
                tmp_path = tmp_file.name
            try:
                storage_client.download_file_to_path(storage_key, tmp_path)
                result = _dedupe_document(doc_id, tmp_path, session, file_ext=suffix)
            finally:
                try:
                    import os
                    os.unlink(tmp_path)
                except FileNotFoundError:
                    pass
            session.commit()
            return result
        except Exception:
            session.rollback()
            raise
