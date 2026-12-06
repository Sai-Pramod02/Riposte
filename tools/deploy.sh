#!/usr/bin/env bash
# Deploy Riposte to Cloud Run. Usage: PROJECT=my-project tools/deploy.sh
# One instance (in-memory state), WebSockets up to 60 min, no CPU throttling (streaming), warm start.
set -euo pipefail
: "${PROJECT:?set PROJECT}"; REGION="${REGION:-asia-south1}"; SERVICE="${SERVICE:-riposte}"
cd "$(dirname "$0")/.."
gcloud config set project "$PROJECT" >/dev/null
gcloud services enable run.googleapis.com cloudbuild.googleapis.com artifactregistry.googleapis.com secretmanager.googleapis.com aiplatform.googleapis.com
if ! gcloud secrets describe gemini-api-key >/dev/null 2>&1; then
  set -a; . ./.env; set +a
  printf '%s' "$GEMINI_API_KEY" | gcloud secrets create gemini-api-key --data-file=- --replication-policy=automatic
fi
if ! gcloud secrets describe riposte-agent-key >/dev/null 2>&1; then
  # shared secret between the Riposte API and the Fraud Desk agent on Agent Engine
  python3 -c "import secrets; print(secrets.token_urlsafe(32), end='')" | \
    gcloud secrets create riposte-agent-key --data-file=- --replication-policy=automatic
fi
PN=$(gcloud projects describe "$PROJECT" --format='value(projectNumber)')
# Cloud Run calls Gemini on Vertex AI as its own service account (no API key quota, billed to the project)
gcloud projects add-iam-policy-binding "$PROJECT" --member="serviceAccount:${PN}-compute@developer.gserviceaccount.com" \
  --role=roles/aiplatform.user --condition=None -q >/dev/null
for s in gemini-api-key riposte-agent-key; do
  gcloud secrets add-iam-policy-binding $s --member="serviceAccount:${PN}-compute@developer.gserviceaccount.com" \
    --role=roles/secretmanager.secretAccessor >/dev/null
done
gcloud run deploy "$SERVICE" --source . --region "$REGION" --allow-unauthenticated \
  --set-secrets GEMINI_API_KEY=gemini-api-key:latest,RIPOSTE_AGENT_KEY=riposte-agent-key:latest \
  --set-env-vars VERTEX_PROJECT="$PROJECT" \
  --timeout 3600 --min-instances 1 --max-instances 1 --concurrency 200 \
  --no-cpu-throttling --cpu-boost --session-affinity --memory 1Gi --cpu 1
gcloud run services describe "$SERVICE" --region "$REGION" --format='value(status.url)'
