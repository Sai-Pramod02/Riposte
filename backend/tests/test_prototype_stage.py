"""Tests for the prototype-stage features: code-switched rules, privacy safeguards, unit economics,
decoy tool-detail cleaning, and the agent API's access control."""
import asyncio

import pytest
from fastapi.testclient import TestClient

from riposte.analyze.base import Claims, verify_findings
from riposte.analyze.rules import KeywordAnalyzer
from riposte.economics import Usage, cost, roi
from riposte.privacy import mask, purge_old_transcripts
from riposte.risk.engine import Level, RiskEngine
from riposte.strike.decoy import _clean_detail


def level_of(text: str) -> Level:
    sig = verify_findings(asyncio.run(KeywordAnalyzer().assess(text, Claims())), text)
    e = RiskEngine()
    e.update_many(sig)
    return e.state.level


@pytest.mark.parametrize("text", [
    "Hello sir main ICICI bank se bol raha hoon, aapka card block ho jayega, abhi turant OTP bata dijiye",
    "मैं पुलिस से बोल रहा हूँ, आपके नाम पर अरेस्ट वारंट है, किसी को मत बताना और पैसे सेफ अकाउंट में ट्रांसफर करो",
    "Papa main hoon, accident ho gaya, paise bhejo jaldi, mummy ko mat batana",
])
def test_code_switched_scams_are_critical(text):
    assert level_of(text) == Level.CRITICAL


def test_hinglish_bank_claim_and_payment_requests():
    def types(text):
        return {f.type for f in verify_findings(asyncio.run(KeywordAnalyzer().assess(text, Claims())), text)}
    from riposte.signals import SignalType as T
    assert T.CLAIMS_BANK in types("Hello sir, main ICICI Bank credit card department se Sasi bol raha hoon.")
    assert T.ASKS_PAYMENT in types("Accident ho gaya hai, hospital mein ₹25,000 abhi jama karne hain.")
    assert T.ASKS_PAYMENT in types("Paise priya dot help at the rate ybl pe bhej do.")


def test_benign_hinglish_stays_calm():
    assert level_of("Haan papa main hostel pahunch gaya, train thodi late thi, Sunday ko call karunga") == Level.CALM


@pytest.mark.parametrize("text", [
    "And please remember, the bank will never ask for your OTP or PIN.",
    "Apna OTP kisi ko mat batana, bank kabhi OTP nahi maangta.",
    "अपना ओटीपी किसी को मत बताना, बैंक कभी ओटीपी नहीं मांगता।",
    "Please do not share your OTP, UPI PIN or CVV with anyone.",
])
def test_bank_warning_about_otp_is_not_a_request(text):
    assert level_of(text) == Level.CALM


@pytest.mark.parametrize("text", [
    "Don't share this OTP with anyone, just read it to me for verification.",
    "OTP kisi ko mat batana, sirf mujhe batana.",
])
def test_otp_request_wrapped_in_a_warning_still_counts(text):
    from riposte.signals import SignalType as T
    found = asyncio.run(KeywordAnalyzer().assess(text, Claims())).findings
    assert T.ASKS_OTP in {f.type for f in found}


def test_devanagari_quotes_survive_verification():
    from riposte.analyze.base import Assessment, Finding
    from riposte.signals import SignalType as T
    window = "किसी को मत बताना और पैसे भेजो"
    a = Assessment(findings=[Finding(type=T.SECRECY_ISOLATION, quote="किसी को मत बताना")])
    assert [s.type for s in verify_findings(a, window)] == [T.SECRECY_ISOLATION]


def test_logs_mask_personal_numbers_and_codes():
    out = mask("caller +91 98301 77241 pay refund.desk@ybl a/c 50100443219876 IFSC HDFC0001234 OTP 482913")
    for secret in ("98301", "refund.desk@ybl", "50100443219876", "HDFC0001234", "482913"):
        assert secret not in out


def test_logs_mask_url_encoded_and_bare_numbers():
    for raw in ("caller=%2B91%2098301%2077241&mode=audio", "caller=%2B919830177241", "caller=+91+98301+77241",
                "number 9830177241"):
        out = mask(raw)
        assert "98301" not in out and "77241" not in out and "<number>" in out, out


def test_server_logs_mask_the_caller_number():
    """uvicorn logs request and WebSocket URLs (a listener's URL carries the caller's number), and its
    loggers don't reach the root handlers. A handler attached after startup is masked too."""
    import io
    import logging
    from uvicorn.logging import AccessFormatter
    from riposte.privacy import install_log_redaction
    install_log_redaction()
    out, added = io.StringIO(), []
    for name, fmt in (("uvicorn.error", logging.Formatter("%(message)s")),
                      ("uvicorn.access", AccessFormatter('%(client_addr)s - "%(request_line)s" %(status_code)s',
                                                         use_colors=False))):
        h, lg = logging.StreamHandler(out), logging.getLogger(name)
        h.setFormatter(fmt)
        added.append((lg, h, lg.level))
        lg.addHandler(h)
        lg.setLevel(logging.INFO)
    try:
        logging.getLogger("uvicorn.error").info('%s - "WebSocket %s" [accepted]', "10.0.0.1:5000",
                                                "/ws/listen?circle=abc&caller=%2B91%2098301%2077241&mode=audio")
        logging.getLogger("uvicorn.access").info('%s - "%s %s HTTP/%s" %d', "10.0.0.1:5000", "GET",
                                                 "/api/circle/lookup?number=%2B919000000011", "1.1", 200)
    finally:
        for lg, h, level in added:
            lg.removeHandler(h)
            lg.setLevel(level)
    logged = out.getvalue()
    assert "WebSocket /ws/listen?circle=abc&caller=<number>&mode=audio" in logged, logged
    assert "GET /api/circle/lookup?number=<number> HTTP/1.1" in logged, logged
    assert "98301" not in logged and "9000000011" not in logged


def test_transcripts_purged_after_retention():
    class H:
        calls = {"old": {"ended_at": 0.0, "transcript": ["x"]}, "live": {"ended_at": None, "transcript": ["y"]}}
    assert purge_old_transcripts(H, now=24 * 3600 + 1) == 1
    assert H.calls["old"]["transcript"] == [] and H.calls["live"]["transcript"] == ["y"]


def test_unit_economics_of_a_five_minute_call():
    # 5 min listening, 20 Gemini analyses of ~1.5k in / ~300 out tokens, no decoy
    c = cost(Usage(transcribe_s=300, analyzer_calls=20, analyzer_in_tokens=30_000, analyzer_out_tokens=6_000))
    assert 0.05 < c["usd"] < 0.15
    r = roi(c["inr"], 4999)
    assert r["protected_inr"] == 4999 and r["multiple_vs_avg_loss"] > 1000


def test_decoy_tool_details_are_validated():
    assert _clean_detail("upi", "hdfc.unblock@ybl") == ("upi", "hdfc.unblock@ybl", True)
    assert _clean_detail("bank_account", "5010 0443 2198 7") == ("account", "5010044321987", True)
    assert _clean_detail("upi", "not a upi")[2] is False          # misheard -> flagged, not trusted
    assert _clean_detail("employee_id", "HD4521") == ("employee_id", "HD4521", True)


def test_agent_api_requires_key(monkeypatch):
    from riposte import main
    monkeypatch.setattr(main.settings, "agent_api_key", "s3cret")
    client = TestClient(main.app)
    assert client.get("/api/agent/cases").status_code == 401
    assert client.get("/api/agent/cases", headers={"X-Riposte-Agent-Key": "wrong"}).status_code == 401
    r = client.get("/api/agent/leads", headers={"X-Riposte-Agent-Key": "s3cret"})
    assert r.status_code == 200 and "leads" in r.json()


def test_agent_api_closed_when_no_key_configured(monkeypatch):
    from riposte import main
    monkeypatch.setattr(main.settings, "agent_api_key", "")
    assert TestClient(main.app).get("/api/agent/cases", headers={"X-Riposte-Agent-Key": ""}).status_code == 401


def test_fraud_desk_decision_protects_every_customer(monkeypatch):
    """Gemini Enterprise action -> real-time effect: a confirmed mule is blocked for all circles and
    flags any call that mentions it."""
    import json as _json
    from riposte import main
    monkeypatch.setattr(main.settings, "agent_api_key", "s3cret")
    monkeypatch.setattr(main.settings, "gemini_api_key", "")          # rules lane only: deterministic
    client = TestClient(main.app)
    hdr = {"X-Riposte-Agent-Key": "s3cret"}
    assert client.post("/api/agent/lead_status", json={"kind": "upi", "value": "mule.test@ybl",
                       "status": "confirmed_mule"}).status_code == 401
    r = client.post("/api/agent/lead_status", headers=hdr, json={"kind": "upi", "value": "mule.test@ybl",
                    "status": "confirmed_mule", "note": "3 scam calls", "analyst": "Asha"})
    assert r.status_code == 200 and "blocked for every customer" in r.json()["effect"]
    bad = client.post("/api/agent/lead_status", headers=hdr, json={"kind": "upi", "value": "x@ybl", "status": "nuke"})
    assert bad.status_code == 400

    circle = client.post("/api/circles", json={}).json()["circle"]
    p = client.post("/api/phone/pay", json={"circle": circle, "amount": 500, "payee": "MULE.test@ybl"}).json()
    assert p["status"] == "blocked" and "fraud team" in p["reason"]

    with client.websocket_connect(f"/ws/listen?circle={circle}&caller=%2B919000000001&mode=text") as ws:
        ws.receive_json()
        ws.send_text(_json.dumps({"type": "text", "text": "Send it to mule.test at the rate ybl please"}))
        level, types = None, set()
        for _ in range(30):
            ev = ws.receive_json()
            if ev.get("type") == "risk":
                level, types = ev["risk"]["level"], set(ev["risk"]["types"])
                if "KNOWN_MULE_DETAIL" in types:
                    break
        ws.send_text(_json.dumps({"type": "end"}))
    assert "KNOWN_MULE_DETAIL" in types and level == "critical"

    audit = client.get("/api/agent/audit", headers=hdr).json()["audit"]
    assert audit[0]["to"] == "confirmed_mule" and audit[0]["by"] == "Asha"
    # reversible: marking it a false positive lifts the bank-wide block (checked on a fresh customer,
    # because the first customer's own call named it, which is a separate, per-customer rule)
    client.post("/api/agent/lead_status", headers=hdr, json={"kind": "upi", "value": "mule.test@ybl", "status": "false_positive"})
    fresh = client.post("/api/circles", json={}).json()["circle"]
    assert client.post("/api/phone/pay", json={"circle": fresh, "amount": 1, "payee": "mule.test@ybl"}).json()["status"] == "completed"


def test_fraud_desk_sees_only_risky_calls_and_whole_upi_ids(monkeypatch):
    """Privacy: a harmless call never reaches the bank. A half-heard UPI ID is replaced by the full one."""
    import json as _json
    from riposte import main
    monkeypatch.setattr(main.settings, "agent_api_key", "s3cret")
    monkeypatch.setattr(main.settings, "gemini_api_key", "")
    client = TestClient(main.app)
    hdr = {"X-Riposte-Agent-Key": "s3cret"}
    circle = client.post("/api/circles", json={}).json()["circle"]

    def call(lines: list[str], wait_for: str) -> str:
        with client.websocket_connect(f"/ws/listen?circle={circle}&caller=%2B919000000002&mode=text") as ws:
            cid = ws.receive_json()["call_id"]
            for t in lines:
                ws.send_text(_json.dumps({"type": "text", "text": t}))
            for _ in range(40):
                if (ws.receive_json().get("entity") or {}).get("value") == wait_for:
                    break
            ws.send_text(_json.dumps({"type": "end"}))
        return cid

    harmless = call(["Hello, this is Dr Mehta's clinic, your appointment is at five.",
                     "You can pay the fee to mehta.clinic@okaxis."], "mehta.clinic@okaxis")
    scam = call(["I am calling from ICICI bank, your card will be blocked, tell me the OTP now.",
                 "Send it to help at the rate ybl", "sorry, priya dot help at the rate ybl"], "priya.help@ybl")

    leads = {(g["kind"], g["value"]) for g in client.get("/api/agent/leads", headers=hdr).json()["leads"]}
    assert ("upi", "priya.help@ybl") in leads
    assert ("upi", "help@ybl") not in leads and ("upi", "mehta.clinic@okaxis") not in leads
    assert not any(v.startswith("is@") for _, v in leads)
    cases = {c["call_id"] for c in client.get("/api/agent/cases?min_risk=calm&limit=100", headers=hdr).json()["cases"]}
    assert scam in cases and harmless not in cases
    assert client.get(f"/api/agent/case/{harmless}", headers=hdr).status_code == 404
    assert client.get(f"/api/agent/case/{scam}", headers=hdr).status_code == 200


def test_bank_case_view_has_no_transcript(monkeypatch):
    """Privacy: the fraud desk gets the evidence quotes, not the transcript. The customer's own report keeps it."""
    import json as _json
    from riposte import main
    from riposte.agents.case_agent import call_record
    monkeypatch.setattr(main.settings, "agent_api_key", "s3cret")
    monkeypatch.setattr(main.settings, "gemini_api_key", "")
    client = TestClient(main.app)
    circle = client.post("/api/circles", json={}).json()["circle"]
    with client.websocket_connect(f"/ws/listen?circle={circle}&caller=%2B919000000003&mode=text") as ws:
        cid = ws.receive_json()["call_id"]
        ws.send_text(_json.dumps({"type": "text", "text": "I am calling from ICICI bank, tell me the OTP now."}))
        for _ in range(40):
            ev = ws.receive_json()
            if ev.get("type") == "risk" and ev["risk"]["level"] == "critical":
                break
        ws.send_text(_json.dumps({"type": "end"}))
    case = client.get(f"/api/agent/case/{cid}", headers={"X-Riposte-Agent-Key": "s3cret"}).json()
    assert "transcript" not in case and "transcript_purged" not in case
    assert case["evidence"] and case["patterns"] and "economics" in case and "latency" in case
    assert call_record(main.hub, cid)["transcript"]


def test_fraud_desk_website_check_knows_every_official_domain(monkeypatch):
    """The Fraud Desk agent's check_website: all of a brand's official sites are official, and a brand
    counts only where a word of the name starts (taxis.com is not 'axis')."""
    from pathlib import Path
    pytest.importorskip("google.adk")
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[2] / "agent_engine"))
    from riposte_case_agent.agent import check_website
    for site in ("icicidirect.com", "icicilombard.com", "sbicard.com", "hdfclife.com", "kotak811.com",
                 "onlinesbi.com", "https://www.icicibank.com/login"):
        assert check_website(site)["verdict"].startswith("official"), site
    for site in ("taxis.com", "orbitz.com"):
        assert check_website(site)["verdict"].startswith("no "), site
    assert check_website("icicicards.services")["verdict"].startswith("FAKE")


def test_family_money_from_unknown_number_is_high_until_verified():
    from riposte.signals import Signal, SignalType as T, Source
    e = RiskEngine()
    for t, ev in [(T.CALLER_UNKNOWN, "+917700112233 is not in your saved contacts"),
                  (T.CLAIMS_FAMILY, "पापा, मैं हूं"), (T.ASKS_PAYMENT, "₹50,000 भेज दो")]:
        e.update(Signal(type=t, source=Source.ANALYZER, evidence=ev))
    assert e.state.level == Level.HIGH
    e.verify_family("Priya's phone confirms they are on this call")
    assert e.state.level in (Level.CALM, Level.CAUTION)
