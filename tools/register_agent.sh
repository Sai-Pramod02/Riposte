#!/usr/bin/env bash
# Register the Riposte Fraud Desk (Agent Engine) in a Gemini Enterprise app.
# Usage: PROJECT=my-project APP=<gemini-enterprise app id> ENGINE=<reasoningEngine resource name> tools/register_agent.sh
set -euo pipefail
: "${PROJECT:?}"; : "${APP:?}"; : "${ENGINE:?projects/.../locations/.../reasoningEngines/ID}"
PN=$(gcloud projects describe "$PROJECT" --format='value(projectNumber)')
# Gemini Enterprise calls the agent as its service agent; the agent searches the playbooks as its own.
gcloud projects add-iam-policy-binding "$PROJECT" --condition=None -q \
  --member="serviceAccount:service-$PN@gcp-sa-discoveryengine.iam.gserviceaccount.com" --role=roles/aiplatform.user >/dev/null
for r in roles/discoveryengine.viewer roles/aiplatform.user; do
  gcloud projects add-iam-policy-binding "$PROJECT" --condition=None -q \
    --member="serviceAccount:service-$PN@gcp-sa-aiplatform-re.iam.gserviceaccount.com" --role=$r >/dev/null
done
TOKEN=$(gcloud auth print-access-token)
curl -s -X POST -H "Authorization: Bearer $TOKEN" -H "X-Goog-User-Project: $PROJECT" -H "Content-Type: application/json" \
  "https://discoveryengine.googleapis.com/v1alpha/projects/$PROJECT/locations/global/collections/default_collection/engines/$APP/assistants/default_assistant/agents" \
  -d @- <<JSON
{"displayName": "Riposte Fraud Desk",
 "description": "Scam-call cases from Riposte's live call protection: repeat scammer UPI IDs and accounts (unverified leads), confirm or clear mule accounts (blocks them for every customer), policy answers from the bank's playbooks with citations, cybercrime complaint and STR drafts.",
 "adkAgentDefinition": {
   "toolSettings": {"toolDescription": "Use for questions about scam calls Riposte flagged, scammer payment details, mule-account decisions, fraud policy (RBI, TRAI, I4C, NPCI), and complaint or STR drafts."},
   "provisionedReasoningEngine": {"reasoningEngine": "$ENGINE"}}}
JSON
echo
