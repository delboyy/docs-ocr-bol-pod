from datetime import date as Date, datetime
from typing import Optional, List
from uuid import UUID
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

    @field_validator('supplier_trn')
    @classmethod
    def validate_trn(cls, v):
        if v is not None and v != '':
            if len(v) != 15 or not v.isdigit():
                raise ValueError('TRN must be 15 digits')
        return None if v == '' else v

    @field_validator('currency')
    @classmethod
    def validate_currency(cls, v):
        valid_currencies = ['AED', 'USD', 'EUR', 'GBP', 'SAR', 'QAR', 'KWD', 'BHD', 'OMR', 'EGP', 'JOD', 'LBP']
        if v is not None and v not in valid_currencies:
            raise ValueError(f'Invalid currency. Must be one of: {", ".join(valid_currencies)}')
        return v

    @field_validator('total')
    @classmethod
    def validate_totals(cls, v, info):
        if v is not None:
            subtotal = info.data.get('subtotal')
            vat = info.data.get('vat_amount')
            if subtotal is not None and vat is not None:
                expected = subtotal + vat
                if abs(v - expected) > 0.01:
                    raise ValueError(f'Total {v} does not match subtotal+vat {expected}')
        return v


class DocumentCreate(BaseModel):
    source: str = Field(..., pattern="web|email|whatsapp")
    original_filename: str


class DocumentResponse(BaseModel):
    id: UUID
    company_id: UUID
    source: str
    original_filename: str
    storage_key: str
    mime_type: Optional[str] = None
    status: str
    duplicate_of_doc_id: Optional[UUID] = None
    created_at: datetime
    updated_at: datetime

    class Config:
        from_attributes = True


class ExtractionData(BaseModel):
    vendor_name: Optional[str] = None
    invoice_number: Optional[str] = None
    doc_type: Optional[str] = Field(None, pattern="tax_invoice|simplified_tax_invoice|receipt|credit_note|unknown")
    date: Optional[Date] = None
    currency: Optional[str] = None
    subtotal: Optional[float] = None
    vat_amount: Optional[float] = None
    total: Optional[float] = None
    supplier_trn: Optional[str] = None


class ExtractionResponse(BaseModel):
    id: UUID
    document_id: UUID
    version: int
    extracted_json: dict
    approved_json: Optional[dict] = None
    confidence: float
    flags: List[str]
    notes: Optional[str] = None
    created_at: datetime
    updated_at: datetime

    class Config:
        from_attributes = True


class DocumentWithExtraction(BaseModel):
    document: DocumentResponse
    extraction: Optional[ExtractionResponse] = None


class DocumentListResponse(BaseModel):
    documents: List[DocumentResponse]
    total: int
    page: int
    page_size: int


class ApprovalRequest(BaseModel):
    extraction: ExtractionData


class DuplicateRequest(BaseModel):
    original_doc_id: Optional[str] = None


class ExportQuery(BaseModel):
    from_date: Optional[Date] = None
    to_date: Optional[Date] = None
