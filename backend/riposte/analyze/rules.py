"""Offline keyword analyzer: the fallback when Gemini is slow/unavailable, and the test double.

Deliberately simple and conservative. It always runs alongside the Gemini analyzer,
so a model outage degrades detection rather than disabling it.
"""
from __future__ import annotations

import re

from riposte.analyze.base import Assessment, Claims, Finding
from riposte.signals import SignalType as T

# An amount of money. On its own it is not a request ("a transaction of rupees 12,500 on your card").
_MONEY = r"(\brs\.?\s?\d|₹\s?\d|\brupees\b|\b\d{1,3}(,\d{2,3})+\b|\b\d{3,}\b)"

PATTERNS: list[tuple[T, str]] = [
    (T.CLAIMS_BANK, r"\b(calling from|this is|on behalf of|i am from|i'm from|from)\b[^.?!]{0,30}\b(bank|icici|hdfc|sbi|axis|kotak|card department|credit card)\b"),
    (T.CLAIMS_GOVT_POLICE, r"\b(cbi|police|customs|narcotics|ed officer|enforcement directorate|trai|cyber cell|income tax|court|rbi officer)\b"),
    (T.CLAIMS_FAMILY, r"\b(papa|mummy|mom|dad|it'?s me|beta|bhaiya|didi)\b"),
    (T.ASKS_OTP, r"\b(otp|one time password|verification code|6 digit code|code (we|you) (just )?(sent|received))\b"),
    (T.ASKS_PIN_PASSWORD, r"\b(upi pin|atm pin|mpin|password|cvv)\b"),
    (T.ASKS_CARD_DETAILS, r"\b(card number|expiry date|16 digit|cvv)\b"),
    (T.ASKS_INSTALL_APP, r"\b(install|download)\b[^.?!]{0,40}\b(app|apk|anydesk|teamviewer|quick ?support|lite)\b|\bapk\b"),
    (T.ASKS_SCREEN_SHARE, r"\b(share (your )?screen|screen ?shar|anydesk|teamviewer)\b"),
    (T.ASKS_OPEN_LINK, r"\b(click (on )?(the|this) (link|button)|open (this|the) (link|website|site)|dot (com|in|services|xyz|top|online)|www\.)"),
    # a payment request: "send 80,000 rupees", "the charges are rupees 4,999", "4,999 rupees charges"
    (T.ASKS_PAYMENT, rf"\b(pay|send|transfer|deposit)\b[^.?!]{{0,30}}{_MONEY}|{_MONEY}[^.?!]{{0,25}}\b(pay|send|transfer|deposit)\b"
                     rf"|\b(fees?|charges?)\b[^.?!]{{0,20}}{_MONEY}|{_MONEY}[^.?!]{{0,15}}\b(fees?|charges?)\b|\b(fee|charges?) of\b"),
    (T.ASKS_MOVE_MONEY_SAFE, r"\b(safe account|secure account|verification account|rbi account|move (your|the) (money|funds))\b"),
    (T.URGENCY_FEAR, r"\b(immediately|right now|within (\d+|one|two) (minutes|hours)|will be (blocked|suspended|deactivated|arrested)|arrest warrant|last chance|urgent)\b"),
    (T.SECRECY_ISOLATION, r"\b(don'?t tell|do not tell|keep (this|it) (secret|confidential)|don'?t disconnect|stay on (the )?(call|line)|don'?t inform)\b"),
    (T.REFUSES_VERIFICATION, r"\b(only (through|via) (the |this )?link|not (available )?on (play ?store|app ?store)|can'?t call (you )?back|don'?t call the (branch|bank))\b"),
    (T.TOO_GOOD_TO_BE_TRUE, r"\b(guaranteed returns?|double your money|lottery|you have won|cashback of|refund of)\b"),
]
# Code-switched speech: Hinglish in Roman script, and Hindi in Devanagari (Transcribe Live writes
# Hindi words in Devanagari when the caller switches languages mid-sentence).
HINGLISH: list[tuple[T, str]] = [
    # "main ICICI Bank credit card department se (Sasi) bol raha hoon"
    (T.CLAIMS_BANK, r"\b(bank|icici|hdfc|sbi|axis|kotak)\b[^.?!]{0,40}?\bse\s+(\w+\s+){0,2}?(bol|baat)|बैंक\s*से\s*(बोल|बात)"),
    (T.CLAIMS_GOVT_POLICE, r"\b(police|cbi|customs|crime branch)\s+(station\s+)?se\s+(bol|baat)|पुलिस|सीबीआई|कस्टम्स|गिरफ्तार|अरेस्ट\s*वारंट"),
    (T.CLAIMS_FAMILY, r"\b(papa|mummy|maa|beta)\s+main\s+(hoon|hun)|पापा|मम्मी|मैं\s*(हूँ|हूं)"),
    (T.ASKS_OTP, r"\botp\b.{0,15}\b(bata|bol|share|de|send|bhej)|code\s+(bata|bol)|ओटीपी|कोड\s*(बता|बोल)"),
    (T.ASKS_PIN_PASSWORD, r"\b(pin|password)\s+(bata|bol|daal)|पिन\s*(बता|डाल)"),
    (T.ASKS_INSTALL_APP, r"\b(app|apk)\s+(download|install)\s+kar|ऐप\s*(डाउनलोड|इंस्टॉल)"),
    (T.ASKS_OPEN_LINK, r"\blink\s+(khol|open|par click)|लिंक\s*(खोल|पर)"),
    # a UPI ID can sit between the money and the verb: "paise priya dot help at the rate ybl pe bhej do"
    (T.ASKS_PAYMENT, r"\b(paise|payment|amount|rupaye|rupees|rs|fees?|charges?)\b.{0,60}\b(bhej|transfer|jama|de\s+do|de\s+dijiye|kar(o|na|ein|en)\b|kar\s+(do|dijiye|dena)|kijiye)"
                     r"|(₹\s?\d|\b\d{1,3}(,\d{2,3})+\b|\b(hazaar|hazar|lakh|lac)\b)[^.?!]{0,40}\b(bhej|jama|transfer|de\s+do|de\s+dijiye)"
                     r"|पैसे.{0,30}(भेज|ट्रांसफर|जमा)|पैसे\s*चाहिए|(₹|रुपये|रुपए).{0,25}(भेज|ट्रांसफर|जमा)"
                     r"|(₹|रुपये|रुपए)[^।.?!]{0,20}(चार्ज|फीस|शुल्क)|(चार्ज|फीस|शुल्क)[^।.?!]{0,20}(₹|रुपये|रुपए|\d)"
                     r"|UPI\s*ID.{0,40}(भेज|ट्रांसफर|bhej|transfer)"),
    (T.ASKS_MOVE_MONEY_SAFE, r"\bsafe\s+account\s+mein|सुरक्षित\s*खाते|सेफ\s*अकाउंट"),
    (T.URGENCY_FEAR, r"\b(turant|jaldi|fatafat)\b|\babhi\b.{0,20}\b(karo|kijiye|dijiye|bhejo|bataiye|bata\s+do)|\b(card|account|khata|sim)\s+(band|block)\s+ho\s+jayega|तुरंत|जल्दी|अभी\s*के\s*अभी|(ब्लॉक|बंद)\s*हो\s*जाएगा"),
    (T.SECRECY_ISOLATION, r"\b(kisi|mummy|papa|ghar|family|biwi|beti|bete)\s+(ko|mein|par|walon\s+ko)\s+(mat|na|nahi|kuch\s+mat)\s+bata|call\s+(mat|na)\s+kaat|किसी\s*को\s*(मत|ना)\s*बता|(मम्मी|घर|परिवार)\s*(को|में|वालों\s*को)\s*(मत|ना)\s*बता|फोन\s*(मत|ना)\s*काट"),
]
_compiled = [(t, re.compile(p, re.IGNORECASE)) for t, p in PATTERNS + HINGLISH]

# Genuine banks warn about secrets: "the bank will never ask for your OTP", "OTP kisi ko mat batana".
# Naming the OTP in a warning is not asking for it, unless the same sentence asks anyway.
_SECRET_ASKS = {T.ASKS_OTP, T.ASKS_PIN_PASSWORD, T.ASKS_CARD_DETAILS}
_SECRET = re.compile(r"\b(otp|one time password|pin|mpin|password|cvv)\b|ओटीपी|पिन|पासवर्ड", re.I)
_WARNING = re.compile(
    r"\bnever\s+(ever\s+)?(ask|share|tell|give|disclose|reveal|request|call|send)|\bnever\s+be\s+(shared|disclosed|told|given)"
    r"|\b(don[’']?t|dont|do\s+not|must\s+not|should\s+not)\s+(ever\s+)?(share|tell|give|disclose|reveal|send|forward)"
    r"|\bnot\s+(to\s+)?be\s+(shared|disclosed|told)"
    r"|\b(no\s+(bank|one|employee|officer|official|staff)|nobody)\b[^.?!]{0,30}\b(will|would|should)\s+(ever\s+)?ask"
    r"|\b(mat|na)\s+(bata\w*|bol\w*|dena|dijiye|do|share|bhej\w*)\b|\b(bata|bol|share)\w*\s+(mat|nahi|nahin)\b(?!\s+to\b)"
    r"|\bkabhi\b.{0,30}\b(nahi|nahin)\b(?!\s+to\b)|\b(nahi|nahin)\s+(maang|mang|puch|pooch)|\bshare\s+na\s+(kar|ki)"
    r"|(?<![ऀ-ॿ])(मत|ना|न)\s+(बता|बोल|दे|शेयर|भेज|कर|की)|कभी.{0,30}नहीं(?!\s*तो)|नहीं\s*(मांग|माँग|पूछ)", re.I)
# Asks for it: "sirf mujhe batana", "only to me", or a request that isn't negated in its own clause
# ("...just read it to me", "...OTP bata dijiye", "don't tell anyone about this call, and share the OTP").
_ONLY_ME = re.compile(r"\b(only|just|but|except|sirf|bas|keval)\s+((to|with)\s+)?(me|mujhe|mujhko)\b|(सिर्फ़?|बस|केवल)\s*(मुझे|मुझको)", re.I)
_ASK = re.compile(
    r"\b(tell|read|give|send|share|say|forward|repeat|confirm|provide|spell)\b[^.?!,]{0,25}?\bme\b"
    r"|\b(mujhe|mujhko)\b[^.?!,]{0,20}\b(bata|bol|de|bhej|share|send|padh)|(मुझे|मुझको)[^.?!,।]{0,20}(बता|बोल|दे|दो|भेज|शेयर)"
    r"|\b(share|tell|give|send|read|say|forward|provide|confirm|repeat|enter|type)\s+(it\b|(\w+\s+){0,3}?(otp|code|pin|mpin|password|cvv)\b)"
    r"|\b(otp|code|pin|password|cvv)\s+(\w+\s+){0,2}?(bata|bol|de|bhej|share|send|daal|padh)"
    r"|(ओटीपी|कोड|पिन|पासवर्ड)\s*(\S+\s+){0,2}?(बता|बोल|दे|दो|भेज|शेयर|डाल)", re.I)
# "nahi to" means "otherwise" ("OTP bataiye nahi to card block ho jayega"), not "don't"
_NEGATED = re.compile(r"\b(never|not|no|don[’']?t|dont|won[’']?t|nobody|mat)\b|\b(nahi|nahin)\b(?!\s+to\b)"
                      r"|\bna\s+(bata|bol|de|di|share|kar|ki|bhej)|(?<![ऀ-ॿ])(मत|ना|न)(?![ऀ-ॿ])|नहीं(?!\s*तो)", re.I)
# "If you don't share the OTP, your account will be blocked" is a threat, not a warning.
_IF = re.compile(r"\b(if|unless|agar)\b|अगर", re.I)
_SENTENCE = re.compile(r"[.?!।\n]")
_CLAUSE = re.compile(r"[.?!।\n,;:]|\b(but|just|only|instead|lekin|magar|sirf|bas|balki)\b|लेकिन|मगर|सिर्फ|बस", re.I)


def _around(text: str, i: int, j: int, sep: re.Pattern) -> str:
    """The sentence (or clause) of text that holds text[i:j]."""
    start = max((m.end() for m in sep.finditer(text, 0, i)), default=0)
    end = sep.search(text, j)
    return text[start:end.start() if end else len(text)]


def _warns(sentence: str) -> bool:
    """A protective warning ("never share your OTP"), not a threat inside an "if" clause."""
    for m in _WARNING.finditer(sentence):
        start = max([0, m.start() - 20] + [c.end() for c in _CLAUSE.finditer(sentence, 0, m.start())])
        if not _IF.search(sentence, start, m.start()):
            return True
    return False


def _asks_for_it(sentence: str) -> bool:
    return bool(_ONLY_ME.search(sentence)) or any(
        not _NEGATED.search(_around(sentence, m.start(), m.end(), _CLAUSE)) for m in _ASK.finditer(sentence))


def _only_a_warning(t: T, text: str, m: re.Match) -> bool:
    """True when this mention of a secret (or "don't tell anyone") only warns, and asks for nothing."""
    if t not in _SECRET_ASKS and t != T.SECRECY_ISOLATION:
        return False
    s = _around(text, m.start(), m.end(), _SENTENCE)
    if not _warns(s) or _asks_for_it(s):
        return False
    # "don't tell anyone your OTP" protects the OTP; "don't tell your family" isolates you
    return t != T.SECRECY_ISOLATION or bool(_SECRET.search(_around(text, m.start(), m.end(), _CLAUSE)))


class KeywordAnalyzer:
    async def assess(self, window: str, prior: Claims) -> Assessment:
        findings, seen = [], set()
        for t, rx in _compiled:
            if t in seen:
                continue
            m = next((m for m in rx.finditer(window) if not _only_a_warning(t, window, m)), None)
            if m:
                seen.add(t)
                findings.append(Finding(type=t, quote=m.group(0), confidence=0.7))
        return Assessment(findings=findings, claims=prior)
