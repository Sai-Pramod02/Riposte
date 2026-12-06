# Unit economics and ROI

*Models run on **Vertex AI under the bank's own project**: billed per use, with no per-key quota. Every call is metered in the app (`backend/riposte/economics.py`): seconds of audio transcribed, Gemini tokens used, and decoy audio seconds. The live screen shows "This call so far: ₹…", and the report shows cost against money protected.*

## Cost of one protected call

The rates are Google's list prices (Dec 2026), with ₹88 per US$ assumed.

| Step | Model | Rate | Typical 5-minute scam call |
|---|---|---|---|
| Listening | Gemini 3.5 Transcribe Live (Vertex AI) | $0.009 / min | 5 min → $0.045 |
| Understanding | Gemini 3.5 Flash-Lite, minimal thinking (Vertex AI, Mumbai) | $0.30 / M input tokens, $2.50 / M output tokens | ~20 analyses × ~1.5k in / ~300 out → ~$0.024 |
| Strike (only if the user taps it) | Gemini 3.8 Live, native audio (Vertex AI) | $0.0045 / min in, $0.018 / min out | 3 min, AI talks about half the time → ~$0.04 |
| **Total** | | | **~$0.07 without the decoy (≈ ₹6), ~$0.11 with it (≈ ₹10)** |

**The rule-based lane is free.** Riposte still warns, holds payments and alerts family if Gemini is unavailable.

**Fixed cost:** one always-warm Cloud Run instance (1 vCPU, 1 GiB), about $45 a month at list price. It serves hundreds of concurrent calls, so it rounds to zero per call at scale.

**Fraud Desk agent:** Agent Engine bills only while a request runs ($0.085 per vCPU-hour, $0.009 per GiB-hour; idle time between turns isn't billed). Gemini Enterprise is licensed per analyst seat, not per customer.

## Value side

- **India, 2025:** ₹22,495 crore lost on 28.15 lakh cyber-fraud complaints, about **₹80,000 per complaint** (MHA / I4C).
- **One prevented loss pays for about 13,000 protected calls** (₹80,000 ÷ ₹6).
- **Banks carry the losses directly.** In the UK, banks must reimburse authorised push-payment fraud up to £85,000, split between the sending and receiving bank. RBI's 2026 proposals point the same way. Stopping a payment before it leaves is cheaper than reimbursing it.
- **Network effect:** one analyst confirming a mule account in Gemini Enterprise blocks it for every customer, and the next victim never gets the chance to pay.

## Business model

| Who pays | What | Illustrative price |
|---|---|---|
| Bank (B2B2C) | Per protected customer per month: SDK in the bank's app, risk-context API, Fraud Desk agent | ₹30–50 per customer per month |
| Family plan (B2C) | Trusted-contact alerts across banks | ₹99 per month |

**Example:** a customer who protects 4 suspicious calls a month costs about ₹24–40 in model usage, inside a ₹30–50 licence. Two levers widen the margin:
- **Volume pricing.**
- **The rule-based lane screening first**, so Gemini runs only on calls that look suspicious.
