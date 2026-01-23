import json
from typing import Dict, Any, List, Optional
from worker.llm_providers import LLMProvider


VAT_MATH_TOLERANCE = 0.01


def check_vat_math(extracted_fields: Dict[str, Any]) -> Dict[str, Any]:
    subtotal = extracted_fields.get("subtotal")
    vat_amount = extracted_fields.get("vat_amount")
    total = extracted_fields.get("total")

    if subtotal is None or vat_amount is None or total is None:
        return {"pass": True, "flag": None}

    try:
        subtotal_float = float(subtotal)
        vat_float = float(vat_amount)
        total_float = float(total)
    except (ValueError, TypeError):
        return {"pass": True, "flag": None}

    calculated_total = subtotal_float + vat_float
    diff = abs(calculated_total - total_float)

    if diff <= VAT_MATH_TOLERANCE:
        return {"pass": True, "flag": None}
    else:
        return {"pass": False, "flag": "vat_math_fail"}


UNKNOWN_REQUIRED_FIELDS = ["vendor_name", "date", "total"]

REQUIRED_FIELDS_BY_TYPE = {
    "tax_invoice": ["vendor_name", "date", "subtotal", "vat_amount", "total", "invoice_number"],
    "simplified_tax_invoice": ["vendor_name", "date", "subtotal", "vat_amount", "total"],
    "receipt": ["vendor_name", "date", "total"],
    "credit_note": ["vendor_name", "date", "subtotal", "vat_amount", "total"],
    "unknown": UNKNOWN_REQUIRED_FIELDS,
}


def check_required_fields(extracted_fields: Dict[str, Any], doc_type: str) -> Dict[str, Any]:
    required_fields = REQUIRED_FIELDS_BY_TYPE.get(doc_type, UNKNOWN_REQUIRED_FIELDS)
    missing = []
    flags = []

    for field in required_fields:
        value = extracted_fields.get(field)
        if value is None or (isinstance(value, str) and not value.strip()):
            missing.append(field)
            flag_name = f"missing_{field}"
            flags.append(flag_name)

    return {"missing": missing, "flags": flags}


def llm_self_check(extracted_fields: Dict[str, Any], ocr_payload: Dict[str, Any], llm_provider: LLMProvider) -> Dict[str, Any]:
    ocr_text = ocr_payload.get("text", "")

    critical_fields = ["vendor_name", "date", "total", "subtotal", "vat_amount"]
    present_fields = {k: v for k, v in extracted_fields.items() if k in critical_fields and v}

    if not present_fields:
        return {"pass": False, "flag": "llm_verify_fail"}

    fields_str = json.dumps(present_fields, indent=2)

    prompt = f"""You are a document verification assistant. Verify these extracted fields exist in the OCR text below.

Extracted fields:
{fields_str}

OCR text:
{ocr_text}

Return JSON with {{"verified": true/false, "reasoning": "..."}}"""

    try:
        messages = [
            {"role": "system", "content": "You are a document verification assistant. Always return valid JSON."},
            {"role": "user", "content": prompt}
        ]

        response = llm_provider.call(messages)
        result = json.loads(response)

        if result.get("verified"):
            return {"pass": True, "flag": None}
        else:
            return {"pass": False, "flag": "llm_verify_fail"}
    except Exception:
        return {"pass": False, "flag": "llm_verify_fail"}


PENALTIES = {
    "vat_math_fail": -0.35,
    "missing_total": -0.25,
    "missing_date": -0.15,
    "missing_vendor": -0.15,
    "missing_invoice_number": -0.10,
    "missing_vat": -0.10,
    "missing_subtotal": -0.05,
    "duplicate_suspected": -0.20,
    "llm_verify_fail": -0.15,
    "unknown_document_type": -0.15,
}


def compute_confidence(extracted_fields: Dict[str, Any], validation_results: Dict[str, Any]) -> float:
    confidence = 1.0
    flags = validation_results.get("flags", [])

    for flag in flags:
        penalty = PENALTIES.get(flag, 0)
        confidence += penalty

    confidence = max(0.0, min(1.0, confidence))
    return confidence


def route_document(confidence: float, flags: List[str]) -> str:
    if confidence >= 0.85 and "vat_math_fail" not in flags:
        return "auto_approve"
    elif confidence >= 0.60:
        return "needs_review"
    else:
        return "must_review"
