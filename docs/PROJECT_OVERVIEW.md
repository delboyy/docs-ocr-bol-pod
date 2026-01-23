# Receipt Autopilot (UAE) — Project Overview

## What we’re building (one sentence)
A **WhatsApp-first receipt/invoice intake system** that turns messy documents into **VAT-checked, audit-ready expense records** and exports them as **CSV / Google Sheets**, with a human-review step when confidence is low.

## What it is (plain English)
Companies forward receipts/invoices (WhatsApp, email, or upload). The system:
1) stores the original file,
2) extracts key fields (vendor/date/amount/VAT/invoice #/TRN),
3) checks VAT math + required fields,
4) flags problems + duplicates,
5) outputs a clean row in a spreadsheet and keeps an evidence trail for audits.

## What it is NOT
- Not a full accounting system (we sit *before* Xero/QBO/Zoho etc.)
- Not “just OCR” (we add UAE VAT validation + workflow + audit trail)
- Not “one bot per company” in MVP (we start with **one WhatsApp number** + multi-tenant routing)

## Target customers
UAE SMEs that:
- live in WhatsApp,
- have VAT obligations,
- send paperwork to accountants,
- fear audits or hate chasing invoices.

Examples: trading companies, logistics, contractors, service businesses, small retailers.

## The wedge (why this can win)
- **WhatsApp-first intake** (matches real SME behavior)
- **UAE VAT validity checks** + evidence packs
- **Audit-ready trail** by default
- Handles messy, mixed-language docs better than generic “expense apps”

## MVP scope (first shippable version)
Inputs:
- Web upload (mobile friendly)
- Email forward (e.g., receipts@yourdomain)
- WhatsApp Cloud API (added after pipeline works end-to-end)

Outputs:
- CSV export
- “Push to Google Sheets” export
- Evidence pack in Drive (folder per company)

Core features:
- OCR + field extraction to strict JSON schema
- VAT math checks + required fields checks
- Confidence scoring (auto-approve vs needs review)
- Duplicate detection (exact + near-duplicate)
- Simple review UI (approve/edit)

## Success metrics (MVP)
- >85% of documents auto-extracted with “high confidence”
- <2 minutes average “time-to-clean-row” including review
- Duplicates detected with low false positives
- Export works reliably for accountants

## Non-goals (for MVP)
- Full accounting integrations (QBO/Xero) — later
- Line-item extraction for every invoice — later
- Handwriting OCR — later
