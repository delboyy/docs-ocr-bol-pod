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


class BillOfLadingExtraction(BaseModel):
    """Extraction schema for Bill of Lading documents."""
    bol_number: str = Field(..., description="Bill of Lading number")
    shipper_name: str = Field(..., description="Name of the shipper")
    consignee_name: str = Field(..., description="Name of the consignee")
    notify_party: Optional[str] = Field(None, description="Party to be notified")
    vessel: Optional[str] = Field(None, description="Vessel name")
    voyage_number: Optional[str] = Field(None, description="Voyage number")
    port_of_loading: Optional[str] = Field(None, description="Port of loading")
    port_of_discharge: Optional[str] = Field(None, description="Port of discharge")
    packages_count: Optional[int] = Field(None, ge=0, description="Number of packages")
    package_type: Optional[str] = Field(None, description="Type of packaging (e.g., cartons, pallets)")
    goods_description: Optional[str] = Field(None, description="Description of goods")
    gross_weight: Optional[float] = Field(None, ge=0, description="Gross weight in kg")
    measurement: Optional[float] = Field(None, ge=0, description="Measurement in CBM")
    carrier: Optional[str] = Field(None, description="Carrier or shipping line")
    date: Optional[Date] = Field(None, description="Bill of Lading date")
    special_instructions: Optional[str] = Field(None, description="Any special instructions")
    confidence: float = Field(default=0.0, ge=0.0, le=1.0)
    flags: List[str] = Field(default_factory=list)
    notes: Optional[str] = None


class ProofOfDeliveryExtraction(BaseModel):
    """Extraction schema for Proof of Delivery documents."""
    shipment_reference: str = Field(..., description="Shipment reference or tracking number")
    carrier: str = Field(..., description="Carrier name")
    delivered_to: str = Field(..., description="Name of person/organization receiving delivery")
    delivery_address: str = Field(..., description="Delivery address")
    delivery_date: Optional[Date] = Field(None, description="Date of delivery")
    delivery_time: Optional[str] = Field(None, description="Time of delivery")
    condition: Optional[str] = Field(None, description="Condition of delivery (e.g., good, damaged, refused)")
    signature_name: Optional[str] = Field(None, description="Name of signer")
    signer_id: Optional[str] = Field(None, description="Signer identification")
    comments: Optional[str] = Field(None, description="Additional comments or notes")
    confidence: float = Field(default=0.0, ge=0.0, le=1.0)
    flags: List[str] = Field(default_factory=list)
    notes: Optional[str] = None


class FreightClaimExtraction(BaseModel):
    """Extraction schema for Freight Claims documents."""
    claim_type: str = Field(..., pattern="damage|loss|shortage", description="Type of claim: damage, loss, or shortage")
    claim_reference: Optional[str] = Field(None, description="Unique claim reference number")
    shipment_reference: str = Field(..., description="Related shipment reference")
    bol_number: Optional[str] = Field(None, description="Related Bill of Lading number")
    carrier: str = Field(..., description="Carrier name")
    vessel: Optional[str] = Field(None, description="Vessel name (for ocean freight)")
    voyage: Optional[str] = Field(None, description="Voyage number (for ocean freight)")
    incident_date: Optional[Date] = Field(None, description="Date of incident")
    incident_location: Optional[str] = Field(None, description="Location of incident")
    nature_of_damage: Optional[str] = Field(None, description="Description of damage or loss")
    claimed_amount: Optional[float] = Field(None, ge=0, description="Amount being claimed")
    currency: Optional[str] = Field(None, description="Currency of claimed amount")
    claimant_contact: Optional[str] = Field(None, description="Contact information for claimant")
    carrier_contact: Optional[str] = Field(None, description="Contact information for carrier")
    confidence: float = Field(default=0.0, ge=0.0, le=1.0)
    flags: List[str] = Field(default_factory=list)
    notes: Optional[str] = None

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
