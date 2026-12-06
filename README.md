# Riposte

**When a scammer calls, one person is protected and one scam account gets burned.**

Riposte is an AI guardian for phone scams. It listens to a call on speakerphone and uses Gemini to understand what the caller wants. Its bank holds payments started during a risky call, a trusted family contact is alerted with the evidence, it checks with the real family member's phone, it can hand the call to an AI decoy that pulls out the scammer's payment details, and it writes a report ready to submit as a complaint.

Built for **Build with Google Gemini: Voice & Conversational AI Challenge** (YourStory · Google Cloud · Hack2skill), PS 04: Real-World Voice AI. The demo scenario is a real scam call our team received on 14 Oct 2026: a fake "ICICI card protection" offer that led to a look-alike website and a fake app.

**At the bank, Riposte runs on Gemini Enterprise.** Fraud analysts work on everything protected calls reveal through the **Riposte Fraud Desk** agent (Google ADK on Agent Engine, registered in a Gemini Enterprise app):
- **Repeat scammers:** "which UPI IDs came up in more than one scam call?"
- **Grounded answers:** policy questions are answered from the bank's playbooks via Vertex AI Search, with citations.
- **One action, with the analyst's yes:** confirming a mule account blocks it for every customer and flags any live call that mentions it.

See [docs/GEMINI_ENTERPRISE.md](docs/GEMINI_ENTERPRISE.md).

## Try it live

**https://riposte-598913747102.asia-south1.run.app** (no sign-in)

1. Press **Create my demo**. You get private links for the three screens: the Listener, Ramesh's phone and Priya's phone (his trusted contact).
2. On the Listener, press **Replay the real ICICI scam call (as text)**, or start listening and play a scam call on speaker. The risk rises sentence by sentence, and the latencies are shown on screen (Speech → text only when it hears real audio).
3. At **SCAM ALERT**, try paying ₹4,999 on Ramesh's phone. The payment is held and Priya gets the alert with the evidence.
4. Hand the call to the AI decoy, then end the call and open the report.

The bank's side, the Fraud Desk agent in Gemini Enterprise, needs a Gemini Enterprise licence, so it is shown in the demo video. Setup steps are in [docs/GEMINI_ENTERPRISE.md](docs/GEMINI_ENTERPRISE.md).

## Measured, not claimed

45 test calls streamed in real time to the live deployment: English and Hinglish, clean, and with crowd or traffic noise at 15, 10, 5 and 0 dB. The audio is synthetic: Gemini TTS voices, generated noise and a simulated speaker. Full results are in [docs/LATENCY.md](docs/LATENCY.md).

| | Result |
|---|---|
| Correct verdict (scams reach Critical, the harmless call stays calm) | **every call down to 5 dB of noise**; 44/45 overall |
| False alarms on our one harmless test call (Hinglish), played clean and in 8 noise conditions | **0 of 9** runs |
| Speech → text, after the caller's sentence ends | **1.4 s** median |
| Warning on screen, after the sentence ends | **0.7 s** median (1.4 s at the 95th percentile) |
| Gemini 3.5 Flash-Lite analysis on screen (Vertex AI, Mumbai) | **1.2 s** median |
| AI decoy: tap → first word / reply after the scammer stops / stops when interrupted | **2.8 s** / **1.0 s** / **0.7–0.8 s** (2 of 2 interruptions caught) |
| Cost to protect a 5-minute call (an estimate: metered usage at Google's list prices) | **≈ ₹6** (≈ ₹10 with the decoy); see [docs/ECONOMICS.md](docs/ECONOMICS.md) |

The app shows these latencies live on screen, per sentence (Speech → text only when it hears real audio).

## What it does

| | Feature | How |
|---|---|---|
| 🎙️ | **Listens to the call** | The phone is on speaker; a laptop or tablet streams audio to **Gemini Transcribe Live** |
| 🧠 | **Understands the caller** | **Gemini Flash** returns typed findings in a fixed format. Each finding must quote the caller's exact words, or it is discarded |
| ⚖️ | **Decides by fixed rules, not AI** | An explainable risk engine; every point traces back to evidence |
| 🔗 | **Checks spoken links** | "icici cards dot services" → look-alike + domain age + **Google Web Risk** |
| 🏦 | **Bank calls from a mobile number** | TRAI requires banks to use 1600-series numbers |
| 👨‍👩‍👧 | **"Is it really her?"** | Asks the real family member's phone. Beats any voice clone |
| ⏸️ | **Guards the money** | The bank's own risk-based hold on payments started during or after a risky call (60-min cooling-off). Only the account holder can cancel or release. Self kill switch. Graded OTP guard |
| 👪 | **Trusted contact** | Gets live alerts with the evidence. Can call, ask Papa to cancel or freeze (he decides), or call 1930. No control over his account, matching law in India, the US, UK, Singapore and Australia |
| ⚔️ | **Strikes back** | **Gemini Live** decoy plays a confused elder in Hinglish. It handles interruptions, logs the scammer's UPI IDs, accounts and IDs through **tool calls**, and gives out only planted fake card and account details |
| 🗣️ | **Code-switched and noisy speech** | Hinglish (Roman and Devanagari) in the transcriber, the Gemini analyser and the rule backup; partial text is analysed when crowd noise stops the transcriber finishing sentences |
| 🏛️ | **Fraud Desk on Gemini Enterprise** | ADK agent on Agent Engine: cases, repeat-scammer leads, grounded policy answers, and a confirmation-gated "confirm mule" action that blocks the account bank-wide |
| 🔒 | **Privacy by design** | No audio stored, transcripts deleted after 24 h, logs masked, family sees summaries only. See [docs/PRIVACY_AND_BANK.md](docs/PRIVACY_AND_BANK.md) |
| 🪤 | **Tripwire** | Any use of the planted decoy card shows the bank where the scam cashes out |
| 📝 | **Report** | A **Google ADK** agent with tools writes the action plan and complaint draft. The full call record (evidence, transcript, payments) can be reviewed, saved as PDF and submitted |

## Architecture

```
phone on speaker ))) Listener (browser) ──WS 16 kHz PCM──► Cloud Run (FastAPI)
                                                            ├─ transcribe  Gemini Transcribe Live (rotating sessions)
                                                            ├─ analyze     Gemini Flash (structured, quote-checked) + rule backup
                                                            ├─ risk        fixed rules + floor
                                                            ├─ policy      actions table
                                                            ├─ linkguard   look-alike · RDAP age · Web Risk
                                                            ├─ intel       UPI/account/IFSC/domain extraction
                                                            ├─ guard       BankAdapter (MockBank): hold · release · freeze · tripwire
                                                            ├─ circle      family alerts · presence ping (SSE)
                                                            ├─ strike      Gemini Live decoy
                                                            └─ agents      ADK report agent · Fraud Desk API (/api/agent/*)
Phone app · Family app · Bank console ◄── SSE live events
Bank analyst ─► Gemini Enterprise ─► Fraud Desk agent (ADK on Agent Engine) ─► /api/agent/*: cases · leads · confirm mule
```

Every module sits behind one interface, so listening via a phone line (Twilio), a carrier or a phone maker later changes only the `capture` adapter. The full design, with each decision and how we tried to break it, is in [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

**Golden rule:** the AI never decides whether money is stopped. Fixed rules hold payments; AI adds evidence, coaches, verifies and strikes back. If Gemini is slow or down, a rule-based analyser running alongside it keeps protecting the call.

## Run it locally

```bash
python3 -m venv .venv && .venv/bin/pip install -r backend/requirements.txt
echo 'GEMINI_API_KEY=your-key' > .env
tools/dev.sh start                 # http://localhost:8765
```

Open `/setup` to walk through onboarding (choose "protect myself" or "watch over family", add emergency contacts, done in under a minute), or jump straight to `/listen`, `/phone` and `/family` in separate tabs or devices. The bank console (`/bank`) is future scope. On the Listener, press **Replay the real ICICI scam call (as text)**, or start listening and play a call on speaker.

## Tests

```bash
cd backend && ../.venv/bin/python -m pytest -q        # unit: risk rules, quote check, link guard, extraction
../.venv/bin/python ../tools/api_test.py              # integration: 26 checks incl. live Gemini decoy
node ../tools/ui/ui_test.mjs                          # real browser: 4 screens end to end
../.venv/bin/python ../tools/stream_test.py ../evals/audio/icici_card_protection.wav   # live audio
```

`tools/make_audio.py` synthesises the test calls with Gemini TTS and degrades them to sound like a phone on speaker.

## Deploy (Cloud Run)

```bash
PROJECT=your-project tools/deploy.sh
```

The script uses one instance (in-memory state), 60-minute WebSockets, no CPU throttling and a warm instance. The Gemini key is stored in Secret Manager.

## Roadmap: listening on the phone itself

Ordinary apps can't hear a phone call on Android or iOS. Capturing call audio needs the `CAPTURE_AUDIO_OUTPUT` permission, which Android grants only to **system apps signed or preinstalled by the phone maker**. iOS offers no such route. So one-device listening needs one of:
1. **A phone maker preloading Riposte**, or building it into their dialer (as Google and Samsung do with their own scam detection).
2. **A carrier running it in the network** (as Airtel does for spam).
3. **The call joining our AI through the phone network** (call merge or forwarding via Twilio or Exotel). This works on any phone today, with no permissions.

The `capture` module is the only part that changes.

## Honest limits

- **Two devices are needed today.** Android and iOS don't let ordinary apps hear a phone call. One-device listening needs a phone-maker or carrier partner.
- **Payment holds need a partner bank** (MockBank here). Family members are alerted and can request; they can't act on another adult's account without a mandate or power of attorney. RBI's April 2026 proposal on trusted-person approval is not yet in force.
- **Extracted details are leads for a bank to verify,** never automatic freezes.
- **No call audio is stored.** Family members see summaries only.
- **State is in memory** (single instance). Firestore can replace the `store` module.
