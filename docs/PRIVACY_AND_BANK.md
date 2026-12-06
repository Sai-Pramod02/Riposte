# Bank integration and privacy safeguards

*Answers the judges' question: "clarify bank integration and privacy safeguards".*

## How Riposte plugs into a bank

Riposte never moves, holds or freezes money itself. The **bank** does, through its own systems; Riposte supplies the context the bank can't see: *this customer is on a scam call right now, and here is the evidence.* Every touchpoint sits behind one interface (`BankAdapter`); the prototype uses `MockBank`.

| # | Integration point | Direction | What happens |
|---|---|---|---|
| 1 | **Risk context** | Riposte → bank | When a call reaches High or Critical, Riposte sends a signed event: customer token, level, reason codes, a validity window (24 h), and a call reference. The bank's fraud engine adds step-up checks on new payees, new device logins and large card spends. |
| 2 | **Payment hold** | Bank → Riposte | At payment start, the bank asks "is this customer on a risky call?" (or reads the risk context). If yes, the **bank** applies its own risk-based hold: the UK allows up to D+4, and RBI's 2026 proposal is a 1-hour cooling-off. Only the account holder cancels or releases it. |
| 3 | **Fraud desk on Gemini Enterprise** | Bank staff ↔ Riposte | Analysts work cases and mule-account leads in the bank's Gemini Enterprise app (see [GEMINI_ENTERPRISE.md](GEMINI_ENTERPRISE.md)). Confirming a mule account blocks it as a payee for **every** customer, and any live call that mentions it goes Critical. |
| 4 | **Kill switch** | Customer → bank | The customer's own card and UPI on/off control. RBI's 2020 card-security circular already requires card on/off. |

**Rollout options:**
- **SDK in the bank's app.** The listener, the hold screen and alerts live inside the bank's own app.
- **Server-to-server events** over mTLS, with signed JWTs.
- **Fraud desk** in the bank's own Google Cloud and Gemini Enterprise tenant.

**Data sent to the bank:** only calls that reached High or Critical. For those: time, caller number (and contact name, if saved), risk level, each reason with its evidence (the caller's quoted words or a checked fact), payment details the caller gave (unverified leads), the call's payments, cost and timing. No audio and no transcript.

**Who can do what (legal model, researched for India, the US, the UK, Singapore and Australia):**
- A family member can't act on another adult's account without a mandate, a joint account or a power of attorney.
- So the trusted contact is **alerted** and can **send requests** ("cancel the payment", "call me", "freeze your cards"). The account holder decides.
- RBI's proposed "trusted person approval" for customers aged 70+ is not in force yet. If it becomes law, it maps onto the same request flow.

## Privacy safeguards actually built into the code

| Safeguard | Where in the code |
|---|---|
| **No call audio is stored.** Frames stream to Gemini transcription and are dropped. | `main.py` → `ws_listen` (nothing is written to disk) |
| **Raw transcripts are deleted 24 h after the call ends.** Evidence quotes, risk level and leads stay with the case, because a complaint needs them. | `privacy.py` → `retention_loop`, `purge_old_transcripts` |
| **Logs are masked** before they're written: phone numbers (also URL-encoded ones in request and WebSocket URLs), account numbers, UPI IDs, IFSC codes and OTP/PIN codes. This covers the app's logs and the web server's (uvicorn) logs. | `privacy.py` → `RedactFilter`, `install_log_redaction` (unit-tested) |
| **Family members see summaries only.** No audio, no transcript. | `family.html`, the `family_alert` event |
| **The decoy can't leak card or account data.** Card, account, UPI and OTP values it gives out are planted fakes (honey tokens). Its one real detail is the first name of the family member who set Riposte up, so it can mention them without guessing their gender (a check flags any gendered word in its speech). | `strike/decoy.py` → `persona()` |
| **The bank sees only risky calls.** A call that never reached High stays on the phone. The fraud desk can't list it or open it, and its payment details never enter the mule-lead feed. | `main.py` → `_shared_with_bank` (unit-tested) |
| **The bank never gets the transcript.** Its case view has the evidence quotes, patterns, payment details, payments, cost and timing. The transcript stays in the customer's own report. | `main.py` → `agent_case` (unit-tested) |
| **The fraud-desk agent is read-only except one action.** That action needs the analyst's explicit yes (checked in code), is audited, and is reversible. | `agent_engine/.../agent.py` → `set_lead_status`; `main.py` → `/api/agent/*` |
| **The agent's API needs a secret key** stored in Secret Manager. Without a configured key the API is closed. | `main.py` → `require_agent_key` (unit-tested) |
| **Prompt injection can't fake evidence.** Every AI finding must quote the call exactly, and hard facts come only from code. | `analyze/base.py` → `verify_findings` |
| **Leads are labelled "unverified"** until an analyst confirms them, and never freeze anything on their own. | `/api/agent/leads`, the agent's instructions |
| **No API keys in the code.** Keys live in Secret Manager, mounted at runtime. | `tools/deploy.sh` |

**Consent and law:**
- The protected person switches listening on for each call. The caller's voice is processed transiently for fraud prevention and never stored.
- The design follows India's **DPDP Act 2023** principles (purpose limitation, data minimisation, storage limitation); the Rules were notified in Nov 2025 and phase in to May 2027.
- A legal review is needed before launch.
- India generally allows a party to a call to record it, and Riposte doesn't record audio anyway.

**Data location (as deployed; model targets are in `config.py`):**
- The API, and the call data it keeps in memory, run on Cloud Run in **asia-south1 (Mumbai)**.
- **Transcription (the call audio):** Gemini Transcribe Live on Vertex AI's **global** endpoint, which is not pinned to India.
- **Analyser (transcript text):** Gemini 3.5 Flash-Lite on Vertex AI in **asia-south1 (Mumbai)**. Fallbacks: Vertex AI global, then the Gemini Developer API.
- **AI decoy (call audio while it talks):** Gemini 3.8 Live on Vertex AI in **us-central1 (Iowa, US)**.
- **After-call report agent:** Gemini 3.8 Flash through the Gemini Developer API (API key), not tied to a region.
- Transcription and the decoy also fall back to the Gemini Developer API if Vertex AI fails.
- **Fraud Desk agent:** Agent Engine in **us-central1**, Gemini on Vertex AI's global endpoint, and a playbook data store in Gemini Enterprise's global location.
- A bank deployment would pin regional endpoints and data-residency controls in the bank's own tenant.
