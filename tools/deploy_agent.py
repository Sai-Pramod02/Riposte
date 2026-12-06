"""Deploy the Riposte Fraud Desk agent to Agent Engine (Gemini Enterprise Agent Platform).

usage: PROJECT=learning-491214 python tools/deploy_agent.py [--update <reasoningEngine id>]

- Writes agent_engine/riposte_case_agent/.env (git-ignored) with the Riposte API URL and the agent key
  read from Secret Manager, so no secret is ever committed.
- Uses Application Default Credentials if present; otherwise the active gcloud login's access token
  (same identity, valid for an hour, enough for one deploy).
- Then runs ADK's own `adk deploy agent_engine`.
"""
from __future__ import annotations

import os
import runpy
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
AGENT_DIR = ROOT / "agent_engine" / "riposte_case_agent"
PROJECT = os.environ.get("PROJECT", "learning-491214")
REGION = os.environ.get("REGION", "us-central1")
API_URL = os.environ.get("RIPOSTE_API_URL", "https://riposte-598913747102.asia-south1.run.app")
GCLOUD = shutil.which("gcloud") or str(Path.home() / "google-cloud-sdk" / "bin" / "gcloud")


def sh(*args: str) -> str:
    return subprocess.check_output([GCLOUD, *args], text=True).strip()


def main() -> None:
    key = sh("secrets", "versions", "access", "latest", "--secret", "riposte-agent-key", "--project", PROJECT)
    env = AGENT_DIR / ".env"
    old = os.umask(0o077)
    env.write_text(f"RIPOSTE_API_URL={API_URL}\nRIPOSTE_AGENT_KEY={key}\n"
                   f"RIPOSTE_PLAYBOOKS_DATASTORE=projects/{PROJECT}/locations/global/collections/"
                   f"default_collection/dataStores/riposte-playbooks\n")
    os.umask(old)

    adc = Path.home() / ".config" / "gcloud" / "application_default_credentials.json"
    if not adc.exists() and not os.environ.get("GOOGLE_APPLICATION_CREDENTIALS"):
        import google.auth
        import google.auth._default
        from google.oauth2.credentials import Credentials
        creds = Credentials(token=sh("auth", "print-access-token"), quota_project_id=PROJECT)
        google.auth.default = google.auth._default.default = lambda *a, **k: (creds, PROJECT)
        print("Using the active gcloud login (no Application Default Credentials found).")

    args = ["adk", "deploy", "agent_engine", "--project", PROJECT, "--region", REGION,
            "--display_name", "Riposte Fraud Desk",
            "--description", "Scam-call cases, repeat scammer payment details, confirm or clear mule "
                             "accounts, policy answers with citations, complaint and STR drafts."]
    if "--update" in sys.argv:
        args += ["--agent_engine_id", sys.argv[sys.argv.index("--update") + 1]]
    os.chdir(AGENT_DIR.parent)
    sys.argv = args + [AGENT_DIR.name]
    runpy.run_module("google.adk.cli", run_name="__main__")


if __name__ == "__main__":
    main()
