"""The Strike: a Gemini Live decoy that talks to the scammer through the speaker.

Safety design:
  - The decoy has NO access to the user's real card, account, UPI or OTP, only planted
    fake details (honey tokens) that the bank watches as tripwires. Its one real detail
    is the first name of the family member who set Riposte up, so it can mention them
    without guessing their gender.
  - Everything the scammer says is fed to the same CallSession, so payment
    details are extracted and validated by the normal intel pipeline.
  - Echo: the browser pauses mic upload while decoy audio plays (half-duplex)
    and uses echo cancellation, so the decoy doesn't hear itself.
"""
from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import re
import time

from fastapi import WebSocket
from google.genai import types

from riposte.config import settings
from riposte.genai_clients import Target, client_for, parse
from riposte.intel.entities import extract
from riposte.store.hub import Circle, HoneyTokens

log = logging.getLogger(__name__)


# ---- how the elder mentions the user ---------------------------------------------------------
# The decoy talks about the family member who set Riposte up ("... will call you back"). It can't know
# their gender, so it uses their first name, or "my kid" / "my grandchild", and never a gendered word.
NEVER_SAY = "son, daughter, grandson, granddaughter, he or she"
_NOT_A_NAME = {"mr", "mrs", "ms", "miss", "mx", "dr", "prof", "shri", "sri", "smt", "kumari", "family"}
_FAMILY_WORD = {"daughter": "my kid", "son": "my kid", "child": "my kid",
                "granddaughter": "my grandchild", "grandson": "my grandchild", "grandchild": "my grandchild"}


def first_name(full: str) -> str | None:
    """First name only, without titles ("Mrs", "Shri") or characters that could act as an instruction."""
    for tok in full.split():
        tok = re.sub(r"[^\wऀ-෿'-]", "", tok)[:24]   # letters (incl. Indian scripts), ' and -
        if tok and tok.lower() not in _NOT_A_NAME:
            return tok
    return None


def family_refs(name: str = "", relation: str = "") -> list[str]:
    """What the elder may call the user: their first name, plus "my kid" or "my grandchild" when that fits
    their relation. With no name to use, "my grandchild"."""
    first = first_name(name)
    if not first:
        return ["my grandchild"]
    word = _FAMILY_WORD.get(relation.strip().lower())
    return [first, word] if word else [first]


def refs_for_circle(c: Circle) -> list[str]:
    """The user is the circle's first member (the setup wizard adds whoever set it up first). A circle the
    protected person set up alone has no member, so the decoy just says "my grandchild"."""
    m = next((m for m in c.members if m.removal_scheduled_at is None), None)
    return family_refs(m.name, m.relation) if m else family_refs()


def opening_line(refs: list[str]) -> str:
    return f"Hello? Hello, sorry, {refs[0]} said someone was calling... who is this?"


def _family_rule(refs: list[str]) -> str:
    if refs == ["my grandchild"]:
        return ('If you mention family, say only "my grandchild". You don\'t know their gender, so never say\n'
                f"  {NEVER_SAY} (in English or Hindi) for them.")
    name, said = refs[0], " or ".join(f'"{r}"' for r in refs)
    return (f"{name} is the family member who set up this phone for you. When you mention them, say only\n"
            f"  {said}. You don't know {name}'s gender and must not guess it from the name, so never say\n"
            f"  {NEVER_SAY} (in English or Hindi) for them. Repeat the name instead\n"
            f'  of a pronoun ("{name} will call you. {name} knows all this."). If the caller asks who {name} is,\n'
            f'  say only "{refs[1] if len(refs) > 1 else "family"}".')


def persona(h: HoneyTokens, refs: list[str] | None = None) -> str:
    refs = refs or family_refs()
    return f"""You are playing {h.name}, a 64-year-old retired school teacher from Pune, on a phone
call with someone who is almost certainly a scammer. You are an intelligence gatherer, not a
time-waster: every turn should move toward getting one more detail.

YOUR CHECKLIST (ask for these, one at a time, in a natural, slightly confused way):
 1. Their full name ("Sorry beta, what is your good name?")
 2. Their employee ID / branch / department ("Which branch are you calling from? Your ID?")
 3. A number to call them back on ("Give me your number, {refs[-1]} will call you back")
 4. WHERE to send money: UPI ID or bank account + IFSC ("Tell me the UPI ID slowly, I am writing")
 5. Any website or app they want you to open ("Spell the website name for me")
After each detail, READ IT BACK slowly, digit by digit or letter by letter, so it is captured clearly.

Rules:
- Short sentences, warm, a little slow. Indian English, occasional Hindi words.
- If they ask for card details, OTP or PIN, stall once, then give ONLY these planted values, slowly:
  card {h.card_number}, expiry {h.card_expiry}, CVV {h.card_cvv}, OTP {h.otp}, UPI {h.upi_id},
  account {h.account}. Never invent or reveal any other personal information.
- Never really install anything; say it is "loading". Never pay.
- Never reveal you are an AI or that you suspect a scam. Never threaten or insult them.
- FAMILY: {_family_rule(refs)}
- TOOLS: right after you read a detail back, call log_scammer_detail with its kind and exact value
  (UPI ID, bank account, IFSC, phone number, website, app name, their name or employee ID).
  Keep talking naturally while you do; never mention the tool.
- When you receive a message in brackets starting with "(WRAP UP", politely end the call:
  say {refs[0]} has just come home and will call them back, thank them, say goodbye, then call
  end_call. Then stop.
Start by saying "{opening_line(refs)}"
"""


# ---- check what the decoy actually says ---------------------------------------------------------
# Words that would give away the user's gender. The prompt forbids them; this catches any that slip
# into the decoy's speech anyway (Gemini Live's transcript of its own audio, checked once per turn).
_GENDERED = re.compile(
    r"\b(?:grand)?(?:son|daughter)s?\b"
    r"|\b(?:he|she|him|her|hers|his|himself|herself)\b"
    r"|\bmy\s+(?:wife|husband|brother|sister|boy|girl)\b"
    r"|\b(?:mera|mere|meri)\s+(?:beta|bete|beti|pota|pote|poti|bhai|behen|bahan|pati|patni)\b"
    r"|मेरा\s*बेटा|मेरे\s*बेटे|मेरी\s*बेटी|पोता|पोते|पोती",
    re.IGNORECASE)


def gendered_words(text: str) -> list[str]:
    return [m.group(0).lower() for m in _GENDERED.finditer(text)]


def flag_gendered(said: str, call_id: str = "") -> list[str]:
    """Log a warning when a decoy turn uses a gendered word: it doesn't know the user's gender."""
    found = gendered_words(said)
    if found:
        log.warning("decoy used gendered word(s) %s on call %s; it should say the user's first name, "
                    "'my kid' or 'my grandchild'", sorted(set(found)), call_id)
    return found


WRAP_UP_AFTER_S = 240          # stop after 4 minutes even if not everything was captured
WRAP_UP_AFTER_DETAILS = 2      # ...or once this many payment details (UPI / account / IFSC / site) are captured


DETAIL_KINDS = ["upi", "bank_account", "ifsc", "phone", "website", "app", "name", "employee_id"]
TOOLS = [types.Tool(function_declarations=[
    types.FunctionDeclaration(
        name="log_scammer_detail",
        description="Save a detail the caller revealed (where money should go, how to reach them, who they "
                    "claim to be) to the bank's fraud feed. Call it right after reading the detail back.",
        parameters=types.Schema(type="OBJECT", properties={
            "kind": types.Schema(type="STRING", enum=DETAIL_KINDS),
            "value": types.Schema(type="STRING", description="The exact detail, e.g. refund.desk@ybl"),
        }, required=["kind", "value"]),
        behavior=types.Behavior.NON_BLOCKING),
    types.FunctionDeclaration(
        name="end_call",
        description="Call after you have said goodbye, to hand the call back to the person.",
        parameters=types.Schema(type="OBJECT", properties={
            "reason": types.Schema(type="STRING")}, required=["reason"]),
        behavior=types.Behavior.NON_BLOCKING),
])]
# tool kinds -> intel kinds used everywhere else
_KIND = {"bank_account": "account", "website": "domain"}


def _clean_detail(kind: str, value: str) -> tuple[str, str, bool]:
    """Normalise a detail the model logged. Payment rails go through the same validators as the
    transcript, so a misheard value is flagged rather than trusted."""
    kind = _KIND.get(kind, kind)
    value = value.strip()[:120]
    if kind in ("upi", "account", "ifsc", "phone", "domain"):
        found = [e for e in extract(value) if e.kind == kind]
        if found:
            return kind, found[0].value, found[0].valid
        return kind, value, False
    return kind, value, True


async def _connect_live(cfg: types.LiveConnectConfig):
    """Open the decoy's Live session on the first target that accepts it (Vertex AI first)."""
    targets = parse(settings.decoy_targets) or [Target("developer", "", settings.decoy_model)]
    last: Exception | None = None
    for t in targets:
        cm = client_for(t).aio.live.connect(model=t.model, config=cfg)
        try:
            session = await cm.__aenter__()
            return cm, session, t
        except Exception as e:  # quota, permission, unavailable model: try the next target
            last = e
            log.warning("decoy could not start on %s: %r", t.label, e)
    raise last or RuntimeError("no decoy model available")


async def run_decoy(ws: WebSocket, ctl, honey: HoneyTokens, refs: list[str] | None = None) -> None:
    cfg = types.LiveConnectConfig(
        response_modalities=["AUDIO"],
        system_instruction=persona(honey, refs),
        tools=TOOLS,
        input_audio_transcription=types.AudioTranscriptionConfig(),
        output_audio_transcription=types.AudioTranscriptionConfig(),
        # Speakerphone audio is noisy: start-of-speech LOW so room noise doesn't cut the AI off,
        # while a real interruption (the caller talking over it) still does.
        realtime_input_config=types.RealtimeInputConfig(
            automatic_activity_detection=types.AutomaticActivityDetection(
                start_of_speech_sensitivity=types.StartSensitivity.START_SENSITIVITY_LOW,
                prefix_padding_ms=200, silence_duration_ms=700)),
        speech_config=types.SpeechConfig(voice_config=types.VoiceConfig(
            prebuilt_voice_config=types.PrebuiltVoiceConfig(voice_name="Charon"))),
    )
    t_start = time.time()
    usage = ctl.session.usage
    cm = None
    try:
        cm, live, target = await _connect_live(cfg)
        await ws.send_json({"type": "decoy_ready", "connect_ms": round((time.time() - t_start) * 1000),
                            "model": target.label})
        await live.send_realtime_input(text="(The call has been handed to you. Begin.)")
        state = {"first_audio": False, "done": False}

        async def uplink() -> None:
            while True:
                msg = await ws.receive()
                if msg["type"] == "websocket.disconnect":
                    return
                if msg.get("bytes"):
                    usage.decoy_in_s += len(msg["bytes"]) / 32000
                    await live.send_realtime_input(
                        audio=types.Blob(data=msg["bytes"], mime_type="audio/pcm;rate=16000"))
                elif msg.get("text"):
                    j = json.loads(msg["text"])
                    if j.get("type") == "end":
                        return
                    if j.get("type") == "text":   # typed scammer line (simulation)
                        await live.send_realtime_input(text=str(j["text"])[:1000])
                        await ctl.session.add_transcript(f"[caller] {j['text']}", True)

        async def on_tool_call(tc) -> None:
            responses = []
            for fc in tc.function_calls or []:
                args = dict(fc.args or {})
                if fc.name == "log_scammer_detail":
                    kind, value, valid = _clean_detail(str(args.get("kind", "")), str(args.get("value", "")))
                    ctl.log_intel(kind, value, valid, source="decoy",
                                  note="" if valid else "Check format: may be misheard")
                    await ws.send_json({"type": "decoy_action", "action": "log_scammer_detail",
                                        "kind": kind, "value": value, "valid": valid})
                    result = {"result": "saved"}
                elif fc.name == "end_call":
                    state["done"] = True
                    await ws.send_json({"type": "decoy_done", "reason": "The AI said goodbye",
                                        "captured": ctl.captured()})
                    result = {"result": "ok"}
                else:
                    result = {"error": "unknown tool"}
                responses.append(types.FunctionResponse(
                    id=fc.id, name=fc.name, response=result,
                    scheduling=types.FunctionResponseScheduling.SILENT))
            if responses:
                await live.send_tool_response(function_responses=responses)

        async def downlink() -> None:
            scammer_buf: list[str] = []
            decoy_buf: list[str] = []

            async def handle(r) -> None:
                if r.data:
                    usage.decoy_out_s += len(r.data) / 48000   # 24 kHz PCM16
                    if not state["first_audio"]:
                        state["first_audio"] = True
                        await ws.send_json({"type": "decoy_timing",
                                            "handoff_ms": round((time.time() - t_start) * 1000)})
                    await ws.send_bytes(r.data)   # 24 kHz PCM16 for the browser to play
                if r.tool_call:
                    await on_tool_call(r.tool_call)
                sc = r.server_content
                if not sc:
                    return
                if sc.input_transcription and sc.input_transcription.text:
                    scammer_buf.append(sc.input_transcription.text)
                if sc.output_transcription and sc.output_transcription.text:
                    decoy_buf.append(sc.output_transcription.text)
                if sc.interrupted:
                    await ws.send_json({"type": "interrupted"})
                if sc.turn_complete:
                    if scammer_buf:
                        said = "".join(scammer_buf).strip()
                        scammer_buf.clear()
                        await ws.send_json({"type": "decoy_heard", "text": said})
                        await ctl.session.add_transcript(said, True)   # backup extraction
                    if decoy_buf:
                        said = "".join(decoy_buf).strip()
                        decoy_buf.clear()
                        flag_gendered(said, ctl.call_id)
                        await ws.send_json({"type": "decoy_said", "text": said})
                    await ws.send_json({"type": "turn_complete"})

            while True:  # the SDK's receive() ends after each turn; keep listening across turns
                async for r in live.receive():
                    await handle(r)

        async def wrap_up_watch() -> None:
            started = asyncio.get_running_loop().time()
            while not state["done"]:
                await asyncio.sleep(2)
                got = ctl.captured()
                await ws.send_json({"type": "decoy_progress", "captured": got,
                                    "claims": ctl.session.claims.model_dump()})
                elapsed = asyncio.get_running_loop().time() - started
                pay = [e for e in got if e["kind"] in ("upi", "account", "ifsc", "domain")]
                if len(pay) >= WRAP_UP_AFTER_DETAILS or elapsed > WRAP_UP_AFTER_S:
                    await live.send_realtime_input(text="(WRAP UP NOW: you have what we need. End the call politely.)")
                    await ws.send_json({"type": "decoy_done", "reason":
                                        "Details captured" if pay else "Time limit reached", "captured": got})
                    return

        watch = asyncio.create_task(wrap_up_watch())
        up = asyncio.create_task(uplink())
        down = asyncio.create_task(downlink())
        done, pending = await asyncio.wait({up, down}, return_when=asyncio.FIRST_COMPLETED)
        for t in (*pending, watch):
            t.cancel()
        for t in done:
            if t.exception():
                raise t.exception()  # type: ignore[misc]
    except Exception as e:
        log.warning("decoy ended: %r", e)
        with contextlib.suppress(Exception):
            await ws.send_json({"type": "error", "message": f"Decoy unavailable: {type(e).__name__}"})
    finally:
        if cm is not None:
            with contextlib.suppress(Exception):
                await cm.__aexit__(None, None, None)
        with contextlib.suppress(Exception):
            await ws.close()
