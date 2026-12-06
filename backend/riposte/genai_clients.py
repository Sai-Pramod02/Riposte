"""Where each Gemini model is served from.

Production runs on Vertex AI (Gemini Enterprise Agent Platform) under the project's own identity: no API
key in the request path, no per-key quota, billed to the project, and the analyser runs in Mumbai.
Each job has an ordered list of targets; the next one is used when one fails. The Gemini Developer API
key, if configured, is only the last fallback.

Target spec: "backend:location:model", comma-separated, e.g.
  vertex:asia-south1:gemini-3.5-flash-lite,vertex:global:gemini-3.8-flash,developer::gemini-3.6-flash
"""
from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache

from google import genai
from google.genai import types

from riposte.config import settings


@dataclass(frozen=True)
class Target:
    backend: str     # vertex | developer
    location: str    # Vertex location; "" for developer
    model: str

    @property
    def label(self) -> str:
        return f"{self.model} ({'Vertex AI ' + self.location if self.backend == 'vertex' else 'Gemini API'})"


def parse(spec: str) -> list[Target]:
    out = []
    for item in [x.strip() for x in spec.split(",") if x.strip()]:
        parts = item.split(":")
        if len(parts) == 1:                       # bare model name = developer API
            out.append(Target("developer", "", parts[0]))
        else:
            backend, location, model = (parts + ["", ""])[:3]
            out.append(Target(backend, location, model))
    usable = []
    for t in out:
        if t.backend == "vertex" and not settings.vertex_project:
            continue
        if t.backend == "developer" and not settings.gemini_api_key:
            continue
        usable.append(t)
    return usable


@lru_cache(maxsize=None)
def client(backend: str, location: str = "", timeout_ms: int = 0) -> genai.Client:
    http = types.HttpOptions(timeout=timeout_ms, retry_options=types.HttpRetryOptions(attempts=1)) if timeout_ms else None
    if backend == "vertex":
        return genai.Client(vertexai=True, project=settings.vertex_project, location=location or "global",
                            http_options=http)
    return genai.Client(api_key=settings.gemini_api_key or None, http_options=http)


def client_for(t: Target, timeout_ms: int = 0) -> genai.Client:
    return client(t.backend, t.location, timeout_ms)
