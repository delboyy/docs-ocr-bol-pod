from typing import Optional, Dict, List

from pydantic import BaseModel, Field


class ExtractResult(BaseModel):
    text: str
    markdown: Optional[str] = None
    tables: List[Dict] = Field(default_factory=list)
    meta: Dict = Field(default_factory=dict)


def extract_document(file_path: str, mime_type: str | None = None) -> ExtractResult:
    raise NotImplementedError("Use a concrete extractor implementation.")
