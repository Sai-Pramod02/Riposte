"""Make noisy versions of the test calls: a phone on speaker in a crowded room or on a street.

Noise types:
  crowd   - babble: several talkers, built from time-shifted, reversed speech (speech-like, unintelligible)
  traffic - low rumble (brown noise) with slow swells and occasional horn bursts
SNR is measured on the speech-active parts (from the sidecar timings), so "0 dB" means the noise is as
loud as the caller's voice.

usage: python tools/make_noisy.py [name ...]     (default: every evals/audio/*.wav that has a sidecar)
"""
from __future__ import annotations

import json
import sys
import wave
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
AUDIO = ROOT / "evals" / "audio"
OUT = AUDIO / "noisy"
SNRS = [15, 10, 5, 0]
SR = 16000


def read(path: Path) -> np.ndarray:
    with wave.open(str(path)) as w:
        return np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32) / 32768


def write(path: Path, x: np.ndarray) -> None:
    pcm = (np.clip(x, -1, 1) * 32767).astype(np.int16)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(SR); w.writeframes(pcm.tobytes())


def speech_mask(n: int, lines: list[dict]) -> np.ndarray:
    m = np.zeros(n, dtype=bool)
    for ln in lines:
        m[int(ln["start"] * SR):int(ln["end"] * SR)] = True
    return m


def crowd(n: int, pool: list[np.ndarray], rng: np.random.Generator, talkers: int = 5) -> np.ndarray:
    out = np.zeros(n, dtype=np.float32)
    for _ in range(talkers):
        src = pool[rng.integers(len(pool))][::-1]                  # reversed: speech-like, not words
        src = np.tile(src, int(np.ceil(n / len(src))) + 1)
        off = rng.integers(len(src) - n)
        out += src[off:off + n] * rng.uniform(0.6, 1.0)
    return out


def traffic(n: int, rng: np.random.Generator) -> np.ndarray:
    brown = np.cumsum(rng.normal(0, 1, n)).astype(np.float32)
    brown -= np.convolve(brown, np.ones(4000) / 4000, mode="same")  # remove drift, keep the rumble
    swell = 0.6 + 0.4 * np.sin(2 * np.pi * np.arange(n) / (SR * rng.uniform(4, 9)))
    x = brown * swell
    t = np.arange(int(0.45 * SR)) / SR
    horn = (np.sin(2 * np.pi * 420 * t) + 0.6 * np.sin(2 * np.pi * 840 * t)) * np.hanning(len(t))
    for _ in range(max(1, n // (SR * 8))):                         # about one horn every 8 s
        at = rng.integers(0, n - len(horn))
        x[at:at + len(horn)] += horn.astype(np.float32) * np.std(x) * 3
    return x


def mix(speech: np.ndarray, noise: np.ndarray, mask: np.ndarray, snr_db: float) -> np.ndarray:
    p_s = np.mean(speech[mask] ** 2) if mask.any() else np.mean(speech ** 2)
    p_n = np.mean(noise ** 2)
    noise = noise * np.sqrt(p_s / (p_n * 10 ** (snr_db / 10)))
    out = speech + noise
    peak = np.max(np.abs(out))
    return out / peak * 0.95 if peak > 0.95 else out


def main(names: list[str]) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(11)
    sidecars = sorted(AUDIO.glob("*.json"))
    pool = [read(p.with_suffix(".wav")) for p in sidecars if p.with_suffix(".wav").exists()]
    for sc in sidecars:
        meta = json.loads(sc.read_text())
        if names and meta["name"] not in names:
            continue
        speech = read(sc.with_suffix(".wav"))
        m = speech_mask(len(speech), meta["lines"])
        others = [p for p in pool if len(p) != len(speech)] or pool
        for kind in ("crowd", "traffic"):
            base = crowd(len(speech), others, rng) if kind == "crowd" else traffic(len(speech), rng)
            for snr in SNRS:
                tag = f"{meta['name']}__{kind}_{snr}dB"
                write(OUT / f"{tag}.wav", mix(speech, base, m, snr))
                (OUT / f"{tag}.json").write_text(json.dumps({**meta, "noise": kind, "snr_db": snr}, indent=1))
        print(f"{meta['name']}: {2 * len(SNRS)} noisy versions")


if __name__ == "__main__":
    main(sys.argv[1:])
