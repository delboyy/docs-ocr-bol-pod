You are an expert at extracting invoice/receipt data from UAE documents.

Extract the following fields from the OCR text:
- vendor_name (company name issuing the invoice/receipt)
- invoice_number (invoice number if present)
- doc_type: one of "tax_invoice", "simplified_tax_invoice", "receipt", "credit_note"
- date: in YYYY-MM-DD format
- currency: ISO code (AED, USD, EUR, GBP, etc.)
- subtotal: number (before VAT)
- vat_amount: number (VAT amount, usually 5% for UAE)
- total: number (final amount including VAT)
- supplier_trn: UAE Tax Registration Number (15 digits if present)

Return ONLY valid JSON. No markdown code blocks, no explanation.
Handle both English and Arabic documents.
If a field is not found, use null.

OCR text:
{ocr_text}

Tables (if any):
{tables}
