# Latency and robustness benchmark

Server: `wss://riposte-598913747102.asia-south1.run.app` · 06 Dec 2026 16:08 · 45 recordings streamed in real time.

Each cell is median / 95th percentile, timed from the moment the caller finished the sentence.

| Condition | Correct verdict | Speech → text | Warning on screen | Gemini insight |
|---|---|---|---|---|
| clean | 5/5 | 1.4 s / 1.5 s | 0.8 s / 1.4 s | 1.3 s / 2.6 s |
| crowd 15 dB | 5/5 | 1.4 s / 1.5 s | 0.7 s / 1.3 s | 1.2 s / 2.3 s |
| crowd 10 dB | 5/5 | 1.4 s / 1.5 s | 0.6 s / 1.3 s | 0.9 s / 2.0 s |
| crowd 5 dB | 5/5 | 1.3 s / 1.4 s | 0.8 s / 1.5 s | 1.7 s / 3.3 s |
| crowd 0 dB | 4/5 | 1.0 s / 6.5 s | 0.4 s / 3.4 s | 1.5 s / 6.6 s |
| traffic 15 dB | 5/5 | 1.4 s / 1.5 s | 0.8 s / 1.3 s | 0.9 s / 3.4 s |
| traffic 10 dB | 5/5 | 1.4 s / 1.5 s | 0.6 s / 1.4 s | 1.2 s / 3.0 s |
| traffic 5 dB | 5/5 | 1.4 s / 1.5 s | 0.6 s / 1.0 s | 1.0 s / 3.0 s |
| traffic 0 dB | 5/5 | 1.3 s / 1.4 s | 0.7 s / 1.4 s | 1.6 s / 4.0 s |

Correct verdict: scams reach Critical; the harmless calls stay at Caution or lower.
