#!/usr/bin/env bash
# Create the grounding data store the Fraud Desk agent searches (Vertex AI Search / Gemini Enterprise).
# Usage: PROJECT=my-project tools/kb_setup.sh
set -euo pipefail
: "${PROJECT:?set PROJECT}"; STORE="${STORE:-riposte-playbooks}"; BUCKET="gs://${PROJECT}-riposte-kb"
cd "$(dirname "$0")/.."
gcloud services enable discoveryengine.googleapis.com --project "$PROJECT"
gcloud storage buckets describe "$BUCKET" >/dev/null 2>&1 || \
  gcloud storage buckets create "$BUCKET" --project "$PROJECT" --location us --uniform-bucket-level-access
gcloud storage cp knowledge/*.html "$BUCKET/playbooks/"
TOKEN=$(gcloud auth print-access-token)
API="https://discoveryengine.googleapis.com/v1/projects/$PROJECT/locations/global/collections/default_collection"
H=(-H "Authorization: Bearer $TOKEN" -H "X-Goog-User-Project: $PROJECT" -H "Content-Type: application/json")
curl -s "${H[@]}" -X POST "$API/dataStores?dataStoreId=$STORE" \
  -d '{"displayName":"Riposte scam playbooks","industryVertical":"GENERIC","solutionTypes":["SOLUTION_TYPE_SEARCH"],"contentConfig":"CONTENT_REQUIRED"}' >/dev/null || true
sleep 10
curl -s "${H[@]}" -X POST "$API/dataStores/$STORE/branches/0/documents:import" \
  -d "{\"gcsSource\":{\"inputUris\":[\"$BUCKET/playbooks/*.html\"],\"dataSchema\":\"content\"},\"reconciliationMode\":\"INCREMENTAL\"}"
echo "Import started. Attach '$STORE' to your Gemini Enterprise app under Connected data stores (optional)."
