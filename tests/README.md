# Receipt Autopilot (UAE) - Test Suite

This directory contains the comprehensive test suite for Receipt Autopilot, covering unit tests, integration tests, and test fixtures.

## Directory Structure

```
tests/
├── fixtures/
│   └── golden_outputs.json          # Expected extraction results for sample documents
├── integration/
│   └── test_pipeline.py             # End-to-end pipeline integration tests
├── unit/
│   ├── test_dedupe.py               # Duplicate detection unit tests
│   ├── test_ocr.py                  # OCR processing unit tests
│   ├── test_validate.py             # Validation & confidence scoring tests
│   └── test_extract.py              # LLM extraction unit tests
├── conftest.py                       # Pytest fixtures and configuration
├── __init__.py                       # Empty init file
└── README.md                         # This file
```

## Test Fixtures Required

The following sample documents need to be provided in `tests/fixtures/`:

| Filename | Description | Expected Content |
|----------|-------------|------------------|
| `sample_invoice_ae_en.png` | UAE Tax Invoice (English) | Standard tax invoice with TRN, 5% VAT |
| `sample_invoice_ae_ar.pdf` | UAE Tax Invoice (Arabic) | Arabic tax invoice with RTL text |
| `sample_simplified_invoice.png` | Simplified Tax Invoice | Simplified invoice format |
| `sample_receipt.png` | Cash receipt | Simple cash receipt |
| `sample_credit_note.pdf` | Credit Note | Credit note with negative amounts |

### Sample Document Guidelines

Each sample document should include:
- **Vendor name** - Clear business name
- **Invoice/Receipt number** - Unique identifier
- **Document type** - Invoice, receipt, or credit note clearly labeled
- **Date** - Format: DD/MM/YYYY or YYYY-MM-DD
- **Currency** - AED (UAE Dirham) or other supported currency
- **Line items** - At least 1-2 line items
- **Subtotal** - Sum before tax
- **VAT amount** - 5% for UAE (or appropriate rate)
- **Total** - Subtotal + VAT
- **Supplier TRN** (Tax Registration Number) - Format: 15 digits (e.g., 100123456700003) for tax invoices (optional for simplified invoices and receipts)

## Running Tests

### Prerequisites

```bash
pip install pytest pytest-cov pytest-asyncio
```

### Run All Tests

```bash
pytest
```

### Run Unit Tests Only

```bash
pytest tests/unit/
```

### Run Integration Tests Only

```bash
pytest tests/integration/
```

### Run With Coverage

```bash
pytest --cov=. --cov-report=html
```

### Run Specific Test File

```bash
pytest tests/unit/test_validate.py
```

### Run Specific Test

```bash
pytest tests/unit/test_validate.py::TestVATMath::test_vat_math_calculation
```

## Test Categories

### Unit Tests

#### `test_dedupe.py`
- SHA-256 hash computation
- pHash similarity detection
- Semantic duplicate logic (same invoice + vendor + total within 7 days)

#### `test_ocr.py`
- OCR payload format validation
- PaddleOCR integration
- Surya fallback integration
- Multilingual document handling (English/Arabic)
- Error handling (unsupported formats, empty files)

#### `test_validate.py`
- VAT math calculation (5% for UAE, other rates for different currencies)
- Confidence scoring (completeness, math check, duplicate flag)
- Routing logic (auto-approve vs needs review)
- Extraction field validation

#### `test_extract.py`
- LLM field extraction
- JSON schema validation
- Credit note handling (negative amounts)
- Multilingual extraction
- Error handling (invalid JSON, timeouts)

### Integration Tests

#### `test_pipeline.py`
- Document upload flow (pending → processing → approved/needs_review)
- CSV export functionality
- Duplicate detection flagging
- Document status progression
- Document list filtering

## Golden Outputs

The `golden_outputs.json` file contains expected extraction results for each sample document. Each entry includes:

```json
{
  "filename": {
    "vendor_name": "Company Name",
    "invoice_number": "INV-001",
    "doc_type": "tax_invoice|simplified_tax_invoice|receipt|credit_note",
    "date": "YYYY-MM-DD",
    "currency": "AED",
    "subtotal": 1000.00,
    "vat_amount": 50.00,
    "total": 1050.00,
    "supplier_trn": "100123456700003",
    "confidence_min": 0.90
  }
}
```

## Confidence Scoring Rules

The test suite follows these confidence scoring rules (as per `docs/CONFIDENCE_RULES.md`):

- **Starting score**: 1.0
- **Deductions**:
  - -0.35 if VAT math fails
  - -0.25 if total missing
  - -0.15 if date missing
  - -0.15 if vendor missing
  - -0.10 if invoice_number missing (for invoices)
  - -0.20 if duplicate suspected

- **Routing thresholds**:
  - ≥ 0.85: auto-approve (unless VAT math fails)
  - 0.60–0.84: needs review
  - < 0.60: must review

## Mocking Strategy

External services are mocked for reliable test execution:

- **S3/Storage**: `mock_storage` fixture provides mock boto3 S3 client
- **Celery**: `mock_celery` fixture provides mock task execution
- **LLM**: `mock_llm` fixture provides mock extraction responses
- **OCR**: `mock_ocr` fixture provides mock OCR results

## Test Database

Tests use an in-memory SQLite database that is:
- Created fresh for each test session
- Rolled back after each test
- Completely isolated from production data

## Adding New Tests

1. Create appropriate test file in `tests/unit/` or `tests/integration/`
2. Use existing fixtures from `conftest.py`
3. Follow the naming convention: `test_<module>_<feature>.py`
4. Use parametrized tests for multiple test cases
5. Mock external services appropriately

## Troubleshooting

### Tests failing with import errors

Ensure all dependencies are installed:
```bash
pip install -r requirements.txt
```

### Sample documents missing

Tests that require actual sample files will be skipped if documents are not present in `tests/fixtures/`.

### Database errors

The test database is automatically created and cleaned up. If you see persistent errors, try:
```bash
pytest --create-db
```
