import os
import time
from typing import Any, Dict, List, Optional

from worker.extractors.base import ExtractResult


def _call_first(obj: Any, candidates: list[str]) -> Optional[Any]:
    for name in candidates:
        attr = getattr(obj, name, None)
        if callable(attr):
            try:
                return attr()
            except Exception:
                continue
    return None


def _get_attr_first(obj: Any, candidates: list[str]) -> Optional[Any]:
    for name in candidates:
        if hasattr(obj, name):
            return getattr(obj, name)
    return None


def _extract_text(doc: Any) -> str:
    text = _call_first(doc, ["export_to_text", "to_text", "get_text", "text"])
    if isinstance(text, str):
        return text
    text_attr = _get_attr_first(doc, ["text", "raw_text"])
    if isinstance(text_attr, str):
        return text_attr
    return str(text_attr) if text_attr is not None else ""


def _extract_markdown(doc: Any) -> Optional[str]:
    md = _call_first(doc, ["export_to_markdown", "to_markdown", "as_markdown"])
    if isinstance(md, str):
        return md
    md_attr = _get_attr_first(doc, ["markdown"])
    if isinstance(md_attr, str):
        return md_attr
    return None


def _table_to_dict(table: Any) -> Dict[str, Any]:
    if isinstance(table, dict):
        return table
    to_dict = getattr(table, "to_dict", None)
    if callable(to_dict):
        try:
            return to_dict()
        except Exception:
            pass
    rows = getattr(table, "rows", None)
    if rows is not None:
        return {"rows": rows}
    return {"table": str(table)}


def _extract_tables(doc: Any) -> List[Dict[str, Any]]:
    tables = _get_attr_first(doc, ["tables"])
    if tables is None:
        tables = _call_first(doc, ["get_tables", "extract_tables"])
    if tables is None:
        return []
    try:
        return [_table_to_dict(t) for t in list(tables)]
    except Exception:
        return []


def extract_document(file_path: str, mime_type: str | None = None) -> ExtractResult:
    start = time.time()
    try:
        from docling.document_converter import DocumentConverter
        from docling.datamodel.base_models import InputFormat
    except Exception as e:
        raise RuntimeError(f"Docling is not available: {e}")

    def _env_flag(name: str, default: bool) -> bool:
        raw = os.environ.get(name)
        if raw is None:
            return default
        return raw.strip().lower() in {"1", "true", "yes", "on"}

    converter = DocumentConverter()
    timeout_seconds = float(os.environ.get("DOCLING_TIMEOUT_SECONDS", "60"))
    pdf_ocr_enabled = _env_flag("DOCLING_PDF_OCR", True)
    for fmt in (InputFormat.PDF, InputFormat.IMAGE):
        options = converter.format_to_options.get(fmt)
        if not options or not hasattr(options, "pipeline_options"):
            continue
        pipeline_options = options.pipeline_options
        pipeline_options.document_timeout = timeout_seconds
        pipeline_options.do_picture_description = False
        pipeline_options.do_picture_classification = False
        pipeline_options.do_table_structure = False
        if fmt == InputFormat.PDF:
            pipeline_options.do_ocr = pdf_ocr_enabled
    result = converter.convert(file_path)
    document = getattr(result, "document", result)

    text = _extract_text(document)
    markdown = _extract_markdown(document)
    tables = _extract_tables(document)

    page_count = None
    pages = _get_attr_first(document, ["pages"])
    if pages is not None:
        try:
            page_count = len(pages)
        except Exception:
            page_count = None
    if page_count is None:
        page_count = _get_attr_first(document, ["page_count"])

    meta = {
        "page_count": page_count,
        "doc_type": getattr(result, "doc_type", None),
        "timings": {"total_seconds": round(time.time() - start, 3)},
    }

    return ExtractResult(text=text, markdown=markdown, tables=tables, meta=meta)
