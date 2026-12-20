#!/usr/bin/env bash
# Deletes everything gcp_setup.sh created, so nothing keeps costing money after the
# assessment period (keep it live for 14 days after submitting, then run this).
set -euo pipefail
REGION="asia-south1"
PROJECT="$(gcloud config get-value project 2>/dev/null)"
read -r -p "Delete ALL Team Data Hub resources in $PROJECT? Type the project id to confirm: " ok
[[ "$ok" == "$PROJECT" ]] || { echo "Cancelled."; exit 1; }

for j in prices-hourly news-6h; do gcloud scheduler jobs delete "$j" --location="$REGION" --quiet || true; done
gcloud run services delete team-data-hub --region="$REGION" --quiet || true
for j in migrate pipeline-prices pipeline-news; do gcloud run jobs delete "$j" --region="$REGION" --quiet || true; done
gcloud sql instances delete datahub-db --quiet || true
for s in database-url session-secret finnhub-api-key gnews-api-key google-client-id google-client-secret demo-access-code; do
  gcloud secrets delete "$s" --quiet || true
done
gcloud artifacts repositories delete hub --location="$REGION" --quiet || true
echo "Done. Service accounts and the Workload Identity pool are free and were left in place."
