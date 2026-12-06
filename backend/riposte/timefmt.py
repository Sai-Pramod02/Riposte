"""Times shown to people (fraud desk, reports) are in India Standard Time; the server runs in UTC."""
import time

_IST = 5.5 * 3600   # UTC+5:30, no daylight saving


def ist(ts: float, fmt: str = "%d %b %Y %H:%M") -> str:
    return time.strftime(fmt, time.gmtime(ts + _IST)) + " IST"
