import json
import logging
from pathlib import Path
from typing import Dict, Optional, Any
from datetime import datetime

from pydantic import ValidationError

from worker.llm_providers import get_llm_provider, is_llm_configured
from worker.config import settings
from worker.models import DocumentExtraction
from worker.celery_app import celery_app

logger = logging.getLogger(__name__)


@celery_app.task(name="worker.tasks.extract.llm_extract")
def llm_extract(doc_id: str, ocr_payload: dict) -> Dict[str, Any]:
    if not is_llm_configured():
        return {
            "success": True,
            "extracted_fields": {
                "doc_id": doc_id,
                "company_id": str(ocr_payload.get("company_id", "")),
                "source": ocr_payload.get("source", "web"),
                "doc_type": "unknown",
                "confidence": 0.0,
                "flags": ["llm_skipped"],
                "notes": "LLM disabled or not configured",
            },
            "confidence": 0.0,
            "flags": ["llm_skipped"],
            "notes": "LLM disabled or not configured",
        }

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
