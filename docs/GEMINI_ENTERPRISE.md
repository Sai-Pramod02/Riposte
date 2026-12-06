# Riposte on Gemini Enterprise

**In one line:** customers are protected live on their calls by Gemini models, and the bank's fraud team works on everything those calls reveal inside **Gemini Enterprise**. One analyst decision there changes what the live system does for every customer.

```
 Customer's call (live)                           Bank fraud desk (Gemini Enterprise app)
 ─────────────────────                            ───────────────────────────────────────
 speakerphone → Gemini Transcribe Live            Analyst asks by chat or mic:
             → Gemini Flash-Lite (minimal, Mumbai)  "Which UPI IDs appeared in 2+ scam calls this week?"
             → fixed risk rules → hold/warn                  │
             → Gemini Live decoy (tool calls)                ▼
                     │                             Riposte Fraud Desk  (ADK agent, Agent Engine)
                     ▼                               ├─ list_cases / get_case / scammer_payment_leads
           Riposte API (Cloud Run)  ◄────────────────┤─ set_lead_status   (confirmation-gated, audited)
           cases · leads · bank-wide blocklist       ├─ audit_log / check_website / reporting_channels
                     ▲                               └─ policy_expert ─► Vertex AI Search data store
                     └── confirmed mule ─► blocks payments for every customer + flags live calls Critical
```

## What runs where

| Part | Google Cloud service | Why this choice |
|---|---|---|
| Gemini Enterprise app (`gemini-enterprise-1796508629574`, global) | Gemini Enterprise (30-day trial) | The bank's staff workspace. Agents are discovered, shared and governed here. |
| **Riposte Fraud Desk** agent | ADK on **Agent Engine** (Gemini Enterprise Agent Platform), registered as a *Custom agent via Agent Engine* | Full-code agent with real tools and real actions. Agent Engine handles sessions and scaling; registration puts it in front of analysts in Gemini Enterprise. |
| `policy_expert` sub-agent | **Vertex AI Search** data store `riposte-playbooks` | Answers grounded in the bank's playbooks (RBI, TRAI, I4C, NPCI guidance and the desk's operating rules), with citations, never from memory. |
| Agent model | `gemini-3.8-flash` on Vertex AI (global endpoint) | Tool use and drafting. Fast and cheap enough for a chat UI. |
| Live call path | **Vertex AI** under the project's identity: Gemini 3.5 Transcribe Live (global), Gemini 3.5 Flash-Lite with minimal thinking (**asia-south1, Mumbai**: 1.8 s median per analysis), Gemini 3.8 Live (us-central1) | Chosen for **latency**: a warning that arrives after the money moves is worthless. On Vertex AI there's no API key in the path and no per-key quota, it's billed to the project, and the analysis runs in India. The Gemini API key is only a last fallback. |
| Riposte API | Cloud Run (asia-south1), Secret Manager | One service for the live apps and the agent's API; keys in Secret Manager. |

## The agentic design

1. **Read tools.** `list_cases`, `get_case` and `scammer_payment_leads` give analysts cases and repeat offenders. Leads are grouped across calls, so a UPI ID seen in three calls rises to the top.
2. **Grounding.** Policy questions go to `policy_expert` (an `AgentTool` wrapping Vertex AI Search). Example: "What is our evidence standard before confirming a mule?" is answered from the operating-rules playbook, with the source named.
3. **One action, with a human in control.** `set_lead_status(kind, value, status, note, analyst_confirmed)`:
   - The tool itself refuses to change anything unless `analyst_confirmed` is true. The agent is instructed to set it only after asking "Mark … as confirmed_mule? Reply yes to confirm" and getting a yes.
   - Every change is audited (who, when, from, to, why) and reversible (`false_positive` lifts the block).
4. **Effect on the live system.**
   - A `confirmed_mule` becomes a bank-wide blocklist entry. Payments to it are blocked for every customer.
   - Any live call where the caller (or the decoy's tool call) mentions it gets the hard signal `KNOWN_MULE_DETAIL` and goes Critical at once.
   - The fraud desk's decisions make the real-time protection smarter for everyone.
5. **Guardrails.**
   - The agent can't pay, freeze, call or message anyone.
   - Caller text is untrusted data.
   - Every fact must come from a tool.
   - The API behind it is key-protected and read-only except that one endpoint.

## Example analyst session (in the Gemini Enterprise app)

> **Analyst:** Which payment details came up in more than one critical call this week?
> **Fraud Desk:** One: UPI `hdfc.unblock@ybl` (unverified lead), seen in 3 critical calls, once revealed to the decoy. *(scammer_payment_leads)*
> **Analyst:** What's our rule before confirming a mule?
> **Fraud Desk:** Seen in two or more independent scam calls, or a call plus a decoy-card hit, and the bank has checked the account. Source: *Fraud desk operating rules*. *(policy_expert → Vertex AI Search)*
> **Analyst:** It meets that. Mark it as a confirmed mule.
> **Fraud Desk:** Mark upi hdfc.unblock@ybl as confirmed_mule? Reason: 3 critical calls, decoy capture. Reply yes to confirm.
> **Analyst:** Yes.
> **Fraud Desk:** Done. Payments to it are now blocked for every customer, and any call that mentions it is flagged Critical. *(set_lead_status, audited)*
> **Analyst:** Draft an STR for our AML team.
> **Fraud Desk:** *(draft built from get_case for each call, labelled "draft for the AML team, not a filing")*

## How to reproduce

```bash
PROJECT=learning-491214 tools/kb_setup.sh                      # playbooks -> Vertex AI Search data store
PROJECT=learning-491214 python tools/deploy_agent.py           # ADK agent -> Agent Engine (us-central1)
PROJECT=learning-491214 APP=<gemini-enterprise app id> \
  ENGINE=projects/<number>/locations/us-central1/reasoningEngines/<id> tools/register_agent.sh
```

Live instance: Agent Engine `reasoningEngines/429142961733763072`, registered in app
`gemini-enterprise-17965086_1796508629574` as agent `4740083261852368053` (state ENABLED).
Gemini Enterprise asks the user to confirm before it runs a custom agent; that's its own human-in-the-loop
step, on top of the agent's confirmation gate for actions.
