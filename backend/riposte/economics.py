"""Unit economics: what a protected call actually costs, from metered usage.

Prices are Google's published list prices (USD) as of Dec 2026; change them here if they move.
The rupee rate is an assumption, shown next to every figure that uses it.
"""
from __future__ import annotations

from pydantic import BaseModel

PRICES = {
    "transcribe_per_min": 0.009,         # Gemini 3.5 Transcribe Live, audio in + text out (blended)
    "analyzer_in_per_m": 0.75,           # Gemini 3.6 Flash, per 1M input tokens
    "analyzer_out_per_m": 3.75,          # Gemini 3.6 Flash, per 1M output tokens (incl. thinking)
    "decoy_in_per_min": 0.0045,          # Gemini 3.8 Live, audio in (~1,500 tokens/min at $3/M)
    "decoy_out_per_min": 0.018,          # Gemini 3.8 Live, audio out (~1,500 tokens/min at $12/M)
}
# per 1M tokens (input, output incl. thinking), by analyzer model
ANALYZER_PRICES = {
    "gemini-3.5-flash-lite": (0.30, 2.50),
    "gemini-3.1-flash-lite": (0.30, 2.50),
    "gemini-flash-lite-latest": (0.30, 2.50),
    "gemini-3.6-flash": (0.75, 3.75),
    "gemini-3.8-flash": (0.75, 3.75),
}
USD_INR = 88.0                            # assumption, Dec 2026


def analyzer_usd(model: str, tokens_in: int, tokens_out: int) -> float:
    p_in, p_out = ANALYZER_PRICES.get(model, (PRICES["analyzer_in_per_m"], PRICES["analyzer_out_per_m"]))
    return (tokens_in * p_in + tokens_out * p_out) / 1e6

# India, 2025: Rs 22,495 crore lost on 28.15 lakh cyber-fraud complaints (MHA / I4C)
AVG_LOSS_PER_COMPLAINT_INR = round(22_495e7 / 28.15e5)


class Usage(BaseModel):
    transcribe_s: float = 0.0
    analyzer_calls: int = 0
    analyzer_in_tokens: int = 0
    analyzer_out_tokens: int = 0
    analyzer_usd: float = 0.0           # priced per model at call time
    decoy_in_s: float = 0.0
    decoy_out_s: float = 0.0


def cost(u: Usage) -> dict:
    parts = {
        "listening": u.transcribe_s / 60 * PRICES["transcribe_per_min"],
        "analysis": u.analyzer_usd or (u.analyzer_in_tokens * PRICES["analyzer_in_per_m"]
                                       + u.analyzer_out_tokens * PRICES["analyzer_out_per_m"]) / 1e6,
        "decoy": (u.decoy_in_s * PRICES["decoy_in_per_min"] + u.decoy_out_s * PRICES["decoy_out_per_min"]) / 60,
    }
    usd = sum(parts.values())
    return {
        "usd": round(usd, 4),
        "inr": round(usd * USD_INR, 2),
        "parts_inr": {k: round(v * USD_INR, 2) for k, v in parts.items()},
        "usage": u.model_dump(),
        "usd_inr_assumed": USD_INR,
    }


def roi(cost_inr: float, protected_inr: float) -> dict:
    """protected_inr: money a held/cancelled/blocked payment kept in the account on this call."""
    return {
        "cost_inr": round(cost_inr, 2),
        "protected_inr": round(protected_inr, 2),
        "avg_loss_per_complaint_inr": AVG_LOSS_PER_COMPLAINT_INR,
        "multiple_vs_avg_loss": round(AVG_LOSS_PER_COMPLAINT_INR / cost_inr) if cost_inr > 0 else None,
    }
