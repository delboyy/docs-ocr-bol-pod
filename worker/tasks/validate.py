from typing import Dict, Any, List
from worker.validation_rules import (
    check_vat_math,
    check_required_fields,
    llm_self_check,
    compute_confidence,
    route_document,
)
from worker.llm_providers import get_llm_provider, is_llm_configured
from worker.config import settings
from worker.celery_app import celery_app


@celery_app.task(name="worker.tasks.validate.validate_and_score")
def validate_and_score(extracted_fields: dict, ocr_payload: dict) -> Dict[str, Any]:
    flags = []
    doc_type = extracted_fields.get("doc_type") or "unknown"

    vat_check = check_vat_math(extracted_fields)
    if not vat_check["pass"] and vat_check["flag"]:
        flags.append(vat_check["flag"])

    required_check = check_required_fields(extracted_fields, doc_type)
    flags.extend(required_check["flags"])
    if doc_type == "unknown":
        flags.append("unknown_document_type")

    if is_llm_configured():
        llm_provider = get_llm_provider(settings.LLM_PROVIDER)
        llm_check = llm_self_check(extracted_fields, ocr_payload, llm_provider)
        if not llm_check["pass"] and llm_check["flag"]:
            flags.append(llm_check["flag"])
        llm_verified = llm_check["pass"]
    else:
        llm_check = {"pass": True, "flag": None}
        llm_verified = False

    validation_results = {"flags": flags}

    confidence = compute_confidence(extracted_fields, validation_results)

    routing = route_document(confidence, flags)

    return {
        "confidence": confidence,
        "flags": flags,
        "routing": routing,
        "vat_math_pass": vat_check["pass"],
        "missing_fields": required_check["missing"],
        "llm_verified": llm_verified,
    }
