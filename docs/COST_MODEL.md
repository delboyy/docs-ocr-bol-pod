# Cost Model (Rough, MVP → early customers)

This is a **ballpark**. Real cost depends on volume, OCR/LLM choice, and whether you self-host models.

## Build cost (your time vs paid help)
If you’re building with coding agents and doing it yourself:
- MVP in 3–6 weeks of focused work.
- If you hire help:
  - Part-time dev: ~$1k–$3k/month
  - Full-time contractor: ~$4k–$10k/month (varies wildly)

## Monthly infra (low volume, MVP)
### Hosting
- 1 small VPS (API + worker): $20–$80/mo
- Managed Postgres (optional): $15–$60/mo

### Storage (documents)
Option A: Cloudflare R2 (cheap, zero egress)
- Storage: ~$0.015 per GB-month (after free tier) + request costs
Option B: AWS S3
- Storage around ~$0.023 per GB-month (region dependent) + request + egress costs

### Google APIs
- Google Sheets API: free (quota-limited)
- Google Drive API: free (quota-limited)

### WhatsApp messaging
- WhatsApp Business Platform pricing moved to per-message (effective July 1, 2025).
- Service messages (within the customer-initiated window) are typically free; outbound templates cost per message and vary by country and category.

Also: some BSPs charge a hosted-number monthly fee (commonly around ~$15/number), depending on provider.

### OCR + LLM
- PaddleOCR / Surya: $0 software cost; compute cost is your server.
- LLM cost:
  - Hosted LLM: depends on provider + tokens; can be the biggest variable.
  - Local LLM: more compute, less variable cost, but lower accuracy unless tuned.

## Practical “starter” budget (MVP)
If you keep it simple:
- Infra + storage: ~$50–$200/mo
- WhatsApp: mostly negligible if users initiate chats; template messages add small variable cost
- LLM: plan a separate budget line (start with $50–$300/mo for early pilots)

## Biggest hidden cost
Human review time.
Your pipeline should minimize review, but early on you’ll be checking a lot to build trust.
