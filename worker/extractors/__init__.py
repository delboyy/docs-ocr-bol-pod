import os

from worker.extractors.base import ExtractResult
from worker.extractors import docling_extractor


def get_extractor():
    backend = os.environ.get("EXTRACTOR_BACKEND", "docling").lower()
    if backend == "docling":
        return docling_extractor.extract_document
    raise ValueError(f"Unsupported extractor backend: {backend}")


__all__ = ["ExtractResult", "get_extractor"]
