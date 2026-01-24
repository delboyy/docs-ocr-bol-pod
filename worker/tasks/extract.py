import json
import logging
import re
from datetime import datetime, date as Date
from pathlib import Path
from typing import Dict, Optional, Any

from pydantic import ValidationError

from worker.llm_providers import get_llm_provider, is_llm_configured
from worker.config import settings
from worker.models import DocumentExtraction
from worker.celery_app import celery_app

logger = logging.getLogger(__name__)


def _guess_vendor(lines: list[str]) -> Optional[str]:
    for line in lines:
        cleaned = line.strip()
        if not cleaned:
            continue
        lowered = cleaned.lower()
        if any(token in lowered for token in ["invoice", "tax invoice", "receipt"]):
            continue
        return cleaned
    return None


def _parse_date(text: str) -> Optional[Date]:
    patterns = [
        r"(\d{4})-(\d{2})-(\d{2})",
        r"(\d{2})/(\d{2})/(\d{4})",
        r"(\d{2})-(\d{2})-(\d{4})",
    ]
    for pattern in patterns:
        match = re.search(pattern, text)
        if not match:
            continue
        parts = list(match.groups())
        try:
            if pattern.startswith("(\\d{4})"):
                year, month, day = map(int, parts)
            else:
                day, month, year = map(int, parts)
            return Date(year, month, day)
        except ValueError:
            continue
    return None


def _parse_total(text: str) -> Optional[float]:
    candidates = re.findall(r"(\d{1,3}(?:[\\d,]*)(?:\\.\\d{2})?)", text)
    values = []
    for raw in candidates:
        cleaned = raw.replace(",", "")
        try:
            values.append(float(cleaned))
        except ValueError:
            continue
    if not values:
        return None
    return max(values)


def _fallback_extract(text: str, doc_id: str, company_id: str, source: str) -> Dict[str, Any]:
    lines = [line.strip() for line in text.splitlines()]
    vendor = _guess_vendor(lines)
    parsed_date = _parse_date(text)
    total = _parse_total(text)

    doc_type = "receipt" if total is not None or parsed_date is not None else "unknown"
    extracted_data = {
        "doc_id": doc_id,
        "company_id": company_id,
        "source": source,
        "vendor_name": vendor,
        "doc_type": doc_type,
        "date": parsed_date,
        "total": total,
        "confidence": 0.6,
        "flags": ["llm_skipped", "heuristic_extraction"],
        "notes": "LLM disabled; heuristic extraction from text",
    }

    try:
        validated = DocumentExtraction(**extracted_data)
        extracted_fields = validated.model_dump(mode="json", exclude_none=True)
    except ValidationError:
        extracted_fields = extracted_data
        if isinstance(parsed_date, Date):
            extracted_fields["date"] = parsed_date.isoformat()

    return {
        "success": True,
        "extracted_fields": extracted_fields,
        "confidence": extracted_fields.get("confidence", 0.6),
        "flags": extracted_fields.get("flags", []),
        "notes": extracted_fields.get("notes"),
    }


@celery_app.task(name="worker.tasks.extract.llm_extract")
def llm_extract(doc_id: str, ocr_payload: dict) -> Dict[str, Any]:
    if not is_llm_configured():
        return _fallback_extract(
            ocr_payload.get("text", ""),
            doc_id,
            str(ocr_payload.get("company_id", "")),
            ocr_payload.get("source", "web"),
        )

    provider = get_llm_provider(settings.LLM_PROVIDER)
    
    prompt_path = Path(__file__).parent.parent / "prompts" / "extraction.md"
    
    with open(prompt_path, "r") as f:
        prompt_template = f.read()
    
    def _escape_braces(value: str) -> str:
        return value.replace("{", "{{").replace("}", "}}")

    ocr_text = _escape_braces(ocr_payload.get("text", ""))
    tables = ocr_payload.get("tables", [])
    
    tables_text = _escape_braces(json.dumps(tables) if tables else "None")
    
    prompt = prompt_template.format(
        ocr_text=ocr_text,
        tables=tables_text
    )
    
    messages = [
        {"role": "system", "content": "You are a data extraction assistant for UAE invoices and receipts."},
        {"role": "user", "content": prompt}
    ]
    
    max_retries = 2
    last_error = None
    
    for attempt in range(max_retries):
        try:
            if attempt > 0:
                messages.append({
                    "role": "system",
                    "content": "The previous response was invalid JSON. Fix it and return valid JSON only."
                })
            
            response = provider.call(messages)
            
            response = response.strip()
            if response.startswith("```json"):
                response = response[7:]
            if response.startswith("```"):
                response = response[3:]
            if response.endswith("```"):
                response = response[:-3]
            response = response.strip()
            
            extracted_data = json.loads(response)
            
            extracted_data["doc_id"] = doc_id
            extracted_data["company_id"] = str(ocr_payload.get("company_id", ""))
            extracted_data["source"] = ocr_payload.get("source", "web")
            extracted_data["confidence"] = 0.8
            extracted_data["flags"] = []
            extracted_data["notes"] = None
            
            validated = DocumentExtraction(**extracted_data)
            
            extracted_fields = validated.model_dump(mode="json", exclude_none=True)
            extracted_fields["confidence"] = validated.confidence
            extracted_fields["flags"] = validated.flags
            
            if validated.notes:
                extracted_fields["notes"] = validated.notes
            
            flags = []
            notes = None
            
            if validated.doc_type == "unknown":
                flags.append("unknown_document_type")
            
            if validated.date is None:
                flags.append("missing_date")
            
            if validated.total is None:
                flags.append("missing_total")
            
            if validated.supplier_trn is None and validated.doc_type in ["tax_invoice", "simplified_tax_invoice"]:
                flags.append("missing_trn")
            
            subtotal = validated.subtotal or 0
            vat = validated.vat_amount or 0
            total = validated.total or 0
            
            if subtotal > 0 and vat > 0 and total > 0:
                expected_total = subtotal + vat
                if abs(total - expected_total) > 0.01:
                    flags.append("total_mismatch")
                    notes = f"Total {total} doesn't match subtotal+vat {expected_total}"
            
            return {
                "success": True,
                "extracted_fields": extracted_fields,
                "confidence": validated.confidence,
                "flags": flags,
                "notes": notes
            }
            
        except json.JSONDecodeError as e:
            last_error = f"Invalid JSON: {str(e)}"
            logger.warning(f"Attempt {attempt + 1}: JSON parsing error - {last_error}")
        except ValidationError as e:
            last_error = f"Validation error: {str(e)}"
            logger.warning(f"Attempt {attempt + 1}: Validation error - {last_error}")
        except Exception as e:
            last_error = f"Unexpected error: {str(e)}"
            logger.error(f"Attempt {attempt + 1}: Unexpected error - {last_error}")
            break
    
    return {
        "success": False,
        "extracted_fields": {},
        "confidence": 0.0,
        "flags": ["extraction_failed"],
        "notes": last_error
    }
