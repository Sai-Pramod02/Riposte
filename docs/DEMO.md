# Demo video script (1–2 minutes, Build with Gemini · PS 04)

**The video must show** (from the problem statement), and where each appears:
- live turn-taking with an **interruption**: 0:45
- **code-switched speech with background noise**: 0:08
- a **real backend action**: 0:35 and 1:20
- **visible latency**: 0:20 and 0:55
- **ROI and unit economics**: 1:40
- **Gemini Enterprise**: 1:10

## Setup
- **Laptop A:** `/listen` full screen. A TV or crowd noise plays quietly in the room.
- **Laptop B:** the Gemini Enterprise app, with the **Riposte Fraud Desk** agent open.
- **Phone 1 (Ramesh):** `/phone`. **Phone 2 (Priya):** `/family`.
- **Teammate:** the scammer, reading the Hinglish ICICI script (`evals/scripts.py → HINGLISH_ICICI`) on a real call. Put it on speaker beside laptop A.
- **Backup** if the room or the network misbehaves: the **Replay** button, or play `evals/audio/noisy/hinglish_icici__crowd_10dB.wav` from a speaker.

## Shot list

| Time | Screen | Voice-over |
|---|---|---|
| 0:00–0:08 | The real call log from 14 Oct; the stat "₹22,495 crore lost in 2025" | "Two months ago one of us got this call. Indians lost ₹22,495 crore to scams last year. Riposte stops them during the call." |
| 0:08–0:35 | Listener: Hinglish scam on speaker with noise in the room. Transcript streams in Hindi and English. The meter climbs to **SCAM ALERT** at "icici cards dot services". The **Speed** tiles show *Speech → text 1.4 s · Warning 0.7 s · Gemini 1.2 s*. The coach card says "That website is fake". | "Gemini Transcribe Live hears the call, Hindi and English, even with noise. Gemini Flash-Lite reads intent, and every finding must quote the caller. Fixed rules decide, under a second after the sentence ends." |
| 0:35–0:45 | Phone: tries ₹4,999 and gets **Payment on hold**. Priya's phone gets an alert; she taps "Ask Papa to cancel"; Ramesh cancels. | "The bank holds the payment. His daughter is alerted; only he can cancel, and he does." |
| 0:45–1:10 | Tap **Hand over to Riposte AI**. The decoy (Gemini Live) talks in Hinglish. The scammer **talks over it**: the AI stops at once ("Interruptions handled: 1"). The scammer dictates a UPI ID and the screen shows *"AI saved the UPI ID to the bank's fraud feed"* (a tool call). The tiles show *AI joined in 2.8 s · replies in ~1 s*. | "Now we strike back. Gemini Live takes the call, handles interruptions, and logs the scammer's payment details through tool calls, giving out only planted fake data." |
| 1:10–1:35 | **Gemini Enterprise app:** the analyst asks "Which UPI IDs came up in more than one scam call this week?" → the list. Then "What's our rule before confirming a mule?" → cites the playbook. Then "Mark it as a confirmed mule" → the agent asks for confirmation → "Yes" → *"blocked for every customer"*. | "At the bank, fraud analysts work in Gemini Enterprise. Our ADK agent on Agent Engine finds repeat scammers, cites the bank's playbooks, and with the analyst's yes confirms a mule account." |
| 1:35–1:40 | A **different** customer's phone tries to pay that UPI ID: **Blocked, confirmed scam account**. | "One decision protects every customer." |
| 1:40–1:52 | Report: *about ₹6 to protect this call · money kept: ₹4,999*. The "How fast" panel. The complaint draft. | "Each protected call costs about six rupees. The average reported loss is about eighty thousand." |
| 1:52–2:00 | Architecture slide | "Riposte: one person protected, one scam account burned, every call." |

## Rehearsal checklist
- [ ] Ctrl+Shift+R on every screen; light theme.
- [ ] Phone 30–50 cm from the laptop mic, call volume at maximum, room noise quiet but audible.
- [ ] Gemini Enterprise app signed in, the agent pinned, the first question pre-typed.
- [ ] Run a scam call before recording, so the Fraud Desk has at least two calls with the same UPI ID.
