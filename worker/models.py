from datetime import date as Date
from typing import Optional, List

from pydantic import BaseModel, Field, field_validator


class DocumentExtraction(BaseModel):
    doc_id: str
    company_id: str
    source: str
    vendor_name: Optional[str] = None
    invoice_number: Optional[str] = None
    doc_type: Optional[str] = Field(None, pattern="tax_invoice|simplified_tax_invoice|receipt|credit_note|unknown")
    date: Optional[Date] = None
    currency: Optional[str] = None
    subtotal: Optional[float] = None
    vat_amount: Optional[float] = None
    total: Optional[float] = None
    supplier_trn: Optional[str] = None
    confidence: float = Field(default=0.0, ge=0.0, le=1.0)
    flags: List[str] = Field(default_factory=list)
    notes: Optional[str] = None

    @field_validator("supplier_trn")
    @classmethod
    def validate_trn(cls, v):
        if v is not None and v != "":
            if len(v) != 15 or not v.isdigit():
                raise ValueError("TRN must be 15 digits")
        return None if v == "" else v

    @field_validator("currency")
    @classmethod
    def validate_currency(cls, v):
        valid_currencies = [
            "AED",
            "USD",
            "EUR",
            "GBP",
            "SAR",
            "QAR",
            "KWD",
            "BHD",
            "OMR",
            "EGP",
            "JOD",
            "LBP",
        ]
        if v is not None and v not in valid_currencies:
            raise ValueError(f"Invalid currency. Must be one of: {', '.join(valid_currencies)}")
        return v

    @field_validator("total")
    @classmethod
    def validate_totals(cls, v, info):
        if v is not None:
            subtotal = info.data.get("subtotal")
            vat = info.data.get("vat_amount")
            if subtotal is not None and vat is not None:
                expected = subtotal + vat
                if abs(v - expected) > 0.01:
                    raise ValueError(f"Total {v} does not match subtotal+vat {expected}")
        return v
