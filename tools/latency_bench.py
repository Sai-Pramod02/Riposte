"""Latency and robustness benchmark, measured the way a user experiences it.

listen mode: streams test calls (clean, noisy, Hinglish) in real time through /ws/listen, exactly like
the browser does, and times every sentence from the moment it ENDS:
  speech -> text      first final transcript after the sentence ended
  warning on screen   first risk update with new evidence after it ended (any lane)
  Gemini insight      first risk update from the Gemini lane after it ended
and checks each call reaches its expected level (scams: Critical; harmless calls: Caution or lower).

decoy mode: hands a call to the AI decoy, plays scammer sentences, and times
  handoff             tap -> first word of the AI's voice
  reply               end of the scammer's sentence -> first audio of the AI's reply
  barge-in            scammer starts talking over the AI -> AI stops (server 'interrupted')

usage:
  python tools/latency_bench.py listen [--url URL] [--parallel 4] [--filter hinglish] [--out docs/bench]
  python tools/latency_bench.py decoy  [--url URL] [--wav evals/audio/hinglish_icici.wav]
"""
from __future__ import annotations

import argparse
import asyncio
import json
import statistics
import sys
import time
import wave
from pathlib import Path

import websockets

ROOT = Path(__file__).resolve().parents[1]
AUDIO = ROOT / "evals" / "audio"
ORDER = ["calm", "caution", "high", "critical"]
CHUNK = 1600  # 100 ms of 16 kHz PCM16


def frames(path: Path) -> bytes:
    with wave.open(str(path)) as w:
        assert w.getframerate() == 16000 and w.getnchannels() == 1
        return w.readframes(w.getnframes())


def pct(vals: list[float], q: float) -> float | None:
    if not vals:
        return None
    v = sorted(vals)
    return v[min(len(v) - 1, int(round(q * (len(v) - 1))))]


async def run_listen(url: str, wav: Path, meta: dict) -> dict:
    pcm = frames(wav)
    ws = await websockets.connect(f"{url}/ws/listen?circle=demo&caller=%2B919830177241&mode=audio",
                                  max_size=None, open_timeout=20)
    await ws.recv()   # {"type": "call", ...}
    events: list[tuple[float, dict]] = []

    async def reader():
        try:
            async for m in ws:
                events.append((time.perf_counter(), json.loads(m)))
        except Exception:
            pass

    rd = asyncio.create_task(reader())
    t0 = time.perf_counter()
    for i in range(0, len(pcm), CHUNK * 2):
        await ws.send(pcm[i:i + CHUNK * 2])
        # real time: never send ahead of the clock
        ahead = t0 + (i + CHUNK * 2) / 32000 - time.perf_counter()
        if ahead > 0:
            await asyncio.sleep(ahead)
    await asyncio.sleep(9)   # let the last sentence finish transcribing and analysing
    await ws.send(json.dumps({"type": "end"}))
    await asyncio.sleep(0.5)
    rd.cancel()
    await ws.close()

    lines = meta["lines"]
    per_line = []
    for k, ln in enumerate(lines):
        end = t0 + ln["end"]
        nxt = t0 + (lines[k + 1]["end"] if k + 1 < len(lines) else ln["end"] + 12)
        win = [(t, e) for t, e in events if end <= t < nxt]
        stt = next((t for t, e in win if e.get("type") == "transcript" and e.get("final")), None)
        warn = next((t for t, e in win if e.get("type") == "risk" and e.get("new_signals")), None)
        gem = next((t for t, e in win if e.get("type") == "risk" and e.get("new_signals")
                    and (e.get("timing") or {}).get("lane") == "gemini"), None)
        per_line.append({k2: (round((v - end) * 1000) if v else None) for k2, v in
                         (("stt_ms", stt), ("warn_ms", warn), ("gemini_ms", gem))})
    risks = [(t, e["risk"]["level"]) for t, e in events if e.get("type") == "risk"]
    final = risks[-1][1] if risks else "calm"
    crit_at = next((t - t0 for t, lvl in risks if lvl == "critical"), None)
    ok = (ORDER.index(final) >= ORDER.index(meta["expect"])) if meta.get("expect") else \
         (ORDER.index(final) <= ORDER.index(meta.get("max") or "caution"))
    finals = [e["text"] for _, e in events if e.get("type") == "transcript" and e.get("final")]
    return {"file": wav.name, "name": meta["name"], "noise": meta.get("noise", "clean"),
            "snr_db": meta.get("snr_db"), "expect": meta.get("expect") or f"<= {meta.get('max')}",
            "final_level": final, "pass": ok, "critical_at_s": round(crit_at, 1) if crit_at else None,
            "lines": per_line, "transcript": finals}


async def bench_listen(url: str, parallel: int, flt: str, out: Path) -> None:
    files = sorted(AUDIO.glob("*.json")) + sorted((AUDIO / "noisy").glob("*.json"))
    jobs = [(p.with_suffix(".wav"), json.loads(p.read_text())) for p in files
            if p.with_suffix(".wav").exists() and (not flt or flt in p.stem)]
    print(f"{len(jobs)} recordings, {parallel} at a time, against {url}")
    sem = asyncio.Semaphore(parallel)
    results = []

    async def one(wav, meta):
        async with sem:
            try:
                r = await run_listen(url, wav, meta)
            except Exception as e:
                r = {"file": wav.name, "name": meta["name"], "noise": meta.get("noise", "clean"),
                     "snr_db": meta.get("snr_db"), "error": f"{type(e).__name__}: {e}", "pass": False, "lines": []}
            results.append(r)
            print(f"  {'PASS' if r['pass'] else 'FAIL'}  {wav.name:52s} -> {r.get('final_level', r.get('error'))}"
                  f"  critical@{r.get('critical_at_s')}s")

    await asyncio.gather(*(one(w, m) for w, m in jobs))
    out.mkdir(parents=True, exist_ok=True)
    (out / "listen_results.json").write_text(json.dumps(results, indent=1, ensure_ascii=False))
    report(results, out / "listen_summary.md", url)


def report(results: list[dict], path: Path, url: str) -> None:
    def cond(r):
        return "clean" if r["noise"] == "clean" else f"{r['noise']} {r['snr_db']} dB"
    groups: dict[str, list[dict]] = {}
    for r in results:
        groups.setdefault(cond(r), []).append(r)
    rows = []
    order = ["clean"] + [f"{n} {s} dB" for n in ("crowd", "traffic") for s in (15, 10, 5, 0)]
    for g in order:
        rs = groups.get(g, [])
        if not rs:
            continue
        L = [ln for r in rs for ln in r["lines"]]
        def col(key):
            v = [x[key] for x in L if x.get(key) is not None]
            return f"{pct(v, .5) / 1000:.1f} s / {pct(v, .95) / 1000:.1f} s" if v else "–"
        rows.append(f"| {g} | {sum(r['pass'] for r in rs)}/{len(rs)} | {col('stt_ms')} | {col('warn_ms')} | {col('gemini_ms')} |")
    allL = [ln for r in results if r["noise"] == "clean" for ln in r["lines"]]
    md = [f"# Latency and robustness benchmark", "",
          f"Server: `{url}` · {time.strftime('%d %b %Y %H:%M')} · {len(results)} recordings streamed in real time.", "",
          "Each cell is median / 95th percentile, timed from the moment the caller finished the sentence.", "",
          "| Condition | Correct verdict | Speech → text | Warning on screen | Gemini insight |",
          "|---|---|---|---|---|", *rows, "",
          "Correct verdict: scams reach Critical; the harmless calls stay at Caution or lower.", ""]
    path.write_text("\n".join(md))
    print("\n".join(md))


async def bench_decoy(url: str, wav: Path) -> None:
    meta = json.loads(wav.with_suffix(".json").read_text())
    pcm = frames(wav)
    ws = await websockets.connect(f"{url}/ws/listen?circle=demo&caller=%2B919830177241&mode=text")
    cid = json.loads(await ws.recv())["call_id"]
    await ws.send(json.dumps({"type": "text", "text": "I am from HDFC bank, tell me your OTP now."}))
    await asyncio.sleep(1)
    t_tap = time.perf_counter()
    d = await websockets.connect(f"{url}/ws/decoy?call_id={cid}", max_size=None)
    audio_times: list[float] = []
    interrupts: list[float] = []

    async def reader():
        try:
            async for m in d:
                if isinstance(m, bytes):
                    audio_times.append(time.perf_counter())
                elif json.loads(m).get("type") == "interrupted":
                    interrupts.append(time.perf_counter())
        except Exception:
            pass

    rd = asyncio.create_task(reader())
    while not audio_times and time.perf_counter() - t_tap < 15:
        await asyncio.sleep(0.05)
    handoff = (audio_times[0] - t_tap) * 1000 if audio_times else None
    await asyncio.sleep(6)   # let the AI finish its greeting

    async def play(seg: bytes):
        for i in range(0, len(seg), CHUNK * 2):
            await d.send(seg[i:i + CHUNK * 2])
            await asyncio.sleep(0.1)

    silence = b"\x00\x00" * CHUNK
    replies, barge = [], []
    for k, ln in enumerate(meta["lines"]):
        seg = pcm[int(ln["start"] * 16000) * 2:int(ln["end"] * 16000) * 2]
        if k % 2 == 1:
            # barge-in: nudge the AI into a long answer, wait until it is talking, then talk over it
            await d.send(json.dumps({"type": "text", "text": "Madam, please explain slowly and in detail what you will do now."}))
            start_wait = time.perf_counter()
            speaking = False
            while time.perf_counter() - start_wait < 12:
                if len(audio_times) > 3 and time.perf_counter() - audio_times[-1] < 0.12:
                    speaking = True
                    break
                await d.send(silence); await asyncio.sleep(0.05)
            await asyncio.sleep(0.6)          # let it get into the sentence
            t_barge = time.perf_counter()
            n_int = len(interrupts)
            await play(seg)
            hit = next((t for t in interrupts[n_int:] if t >= t_barge), None)
            if speaking:                       # only count real interruptions
                barge.append((hit - t_barge) * 1000 if hit else None)
        else:
            await play(seg)
        t_end = time.perf_counter()
        n_audio = len(audio_times)
        for _ in range(80):   # up to 8 s of silence for the AI to answer
            await d.send(silence); await asyncio.sleep(0.1)
            if len(audio_times) > n_audio:
                break
        first = next((t for t in audio_times[n_audio:] if t >= t_end), None)
        replies.append((first - t_end) * 1000 if first else None)
        await asyncio.sleep(4)
    await d.send(json.dumps({"type": "end"}))
    await asyncio.sleep(0.5)
    rd.cancel()
    r = [x for x in replies if x is not None]
    b = [x for x in barge if x is not None]
    summary = {"handoff_ms": round(handoff) if handoff else None,
               "reply_ms": [round(x) for x in r], "reply_median_ms": round(statistics.median(r)) if r else None,
               "barge_in_ms": [round(x) if x else None for x in barge],
               "barge_in_detected": f"{len(b)}/{len(barge)}"}
    print(json.dumps(summary, indent=1))
    out = ROOT / "docs" / "bench"
    out.mkdir(parents=True, exist_ok=True)
    (out / "decoy_results.json").write_text(json.dumps({"url": url, "wav": wav.name, **summary}, indent=1))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=["listen", "decoy"])
    ap.add_argument("--url", default="ws://localhost:8765")
    ap.add_argument("--parallel", type=int, default=4)
    ap.add_argument("--filter", default="")
    ap.add_argument("--out", default=str(ROOT / "docs" / "bench"))
    ap.add_argument("--wav", default=str(AUDIO / "hinglish_icici.wav"))
    a = ap.parse_args()
    url = a.url.replace("https://", "wss://").replace("http://", "ws://").rstrip("/")
    if a.mode == "listen":
        asyncio.run(bench_listen(url, a.parallel, a.filter, Path(a.out)))
    else:
        asyncio.run(bench_decoy(url, Path(a.wav)))


if __name__ == "__main__":
    sys.exit(main())
