# Confidence & Validation Rules (MVP)

## Confidence score inputs
- OCR confidence average (if available)
- Schema completeness (% of required fields present)
- VAT math check pass/fail
- LLM self-check pass/fail

## Suggested scoring (simple)
Start at 1.0 and subtract:
- -0.35 if VAT math fails
- -0.25 if total missing
- -0.15 if date missing
- -0.15 if vendor missing
- -0.10 if invoice_number missing (for invoices)
- -0.20 if duplicate suspected

Clamp 0..1

## Routing thresholds
- >= 0.85: auto-approve (unless VAT math fails)
- 0.60–0.84: needs review
- < 0.60: must review

## Duplicate detection
- Exact hash match → duplicate confirmed
- pHash distance below threshold → duplicate suspected
- Same invoice_number + vendor + total within 7 days → duplicate suspected
