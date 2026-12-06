"""Privacy safeguards that run in the server itself (not just in the docs).

- Logs are masked: a logging filter hides phone numbers (also URL-encoded ones in request URLs),
  account numbers, UPI IDs and OTPs, in the app's logs and in uvicorn's request logs.
- Raw transcripts are deleted 24 hours after a call ends; the evidence quotes, risk level and
  extracted payment details stay with the case file (that is what a complaint needs).
- No call audio is ever stored: audio frames are streamed to transcription and dropped.
"""
from __future__ import annotations

import asyncio
import logging
import re
import time

TRANSCRIPT_RETENTION_S = 24 * 3600


def _url_number(m: re.Match) -> str:
    # mask only phone-length numbers (9+ digits); %2B, %20 and %2D are '+', ' ' and '-' in a URL
    return "<number>" if len(re.sub(r"(?i)%2[0BD]|\D", "", m.group(0))) >= 9 else m.group(0)


_MASKS = [
    (re.compile(r"(?i)\b(otp|code|pin|cvv|mpin)\b(\D{0,12})\d{3,8}\b"), r"\1\2<code>"),
    (re.compile(r"\b[\w.\-]{2,64}@[a-zA-Z]{2,20}\b"), "<upi/email>"),
    # numbers in logged URLs: caller=%2B91%2098301%2077241, caller=%2B919830177241, +91+98301+77241
    (re.compile(r"(?i)(%2B|\+)?\d+((%20|%2D|\+|-)\d+)+|%2B\d+"), _url_number),
    (re.compile(r"(?<!\d)(\+?\d[\d\s-]{7,}\d)(?!\d)"), "<number>"),   # bare numbers, 9+ digits
    (re.compile(r"\b[A-Z]{4}0[A-Z0-9]{6}\b"), "<ifsc>"),
]


def mask(text: str) -> str:
    for rx, rep in _MASKS:
        text = rx.sub(rep, text)
    return text


class RedactFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        try:
            msg = record.getMessage()
        except Exception:
            return True
        clean = mask(msg)
        if clean == msg:
            return True
        if record.name == "uvicorn.access" and isinstance(record.args, tuple):
            # its formatter reads the args (client, method, path, ...), so mask each one in place
            record.args = tuple(mask(a) if isinstance(a, str) else a for a in record.args)
        else:
            record.msg, record.args = clean, ()
        return True


_filter = RedactFilter()
# uvicorn's loggers don't pass records to the root handlers, and they log request URLs: a listener's
# WebSocket URL carries the caller's number.
_SERVER_LOGGERS = ("uvicorn", "uvicorn.error", "uvicorn.access")


def install_log_redaction() -> None:
    """Mask the root and uvicorn log handlers. Safe to call again once the server has added its own
    handlers; the filter on each logger also covers handlers attached later."""
    for name in ("", *_SERVER_LOGGERS):
        lg = logging.getLogger(name)
        for f in (lg, *lg.handlers):
            f.addFilter(_filter)


def purge_old_transcripts(hub, now: float | None = None) -> int:
    """Drop raw transcripts of calls that ended more than 24 h ago. Returns how many were purged."""
    now = now or time.time()
    n = 0
    for c in hub.calls.values():
        if c.get("ended_at") is not None and now - c["ended_at"] > TRANSCRIPT_RETENTION_S and c.get("transcript"):
            c["transcript"] = []
            c["transcript_purged_at"] = now
            n += 1
    return n


async def retention_loop(hub, every_s: int = 600) -> None:
    while True:
        await asyncio.sleep(every_s)
        try:
            n = purge_old_transcripts(hub)
            if n:
                logging.getLogger("riposte.privacy").info("purged %d transcripts past retention", n)
        except Exception as e:  # never let housekeeping take the server down
            logging.getLogger("riposte.privacy").warning("retention purge failed: %s", e)
