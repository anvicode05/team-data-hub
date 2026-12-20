#!/usr/bin/env bash
# One-time (and safe to re-run) setup of everything on Google Cloud.
#
#   ./infra/gcp_setup.sh --seed     first time: also loads demo data
#   ./infra/gcp_setup.sh            later re-runs: never touches existing data
#
# What it creates (all in one region, Mumbai):
#   Artifact Registry  -> stores the Docker image
#   Cloud SQL          -> managed PostgreSQL 16 (smallest tier)
#   Secret Manager     -> DB URL, API keys, session secret (read from your local .env)
#   Cloud Run service  -> the website, scales to zero when idle
#   Cloud Run jobs     -> migrate, pipeline-prices, pipeline-news
#   Cloud Scheduler    -> runs the pipeline jobs on a timetable
#   Workload Identity  -> lets GitHub Actions deploy WITHOUT a stored key
#
# Secrets are read from .env and piped straight into Secret Manager: never printed.
set -euo pipefail

REGION="asia-south1"
SQL_INSTANCE="datahub-db"
DB_NAME="datahub"
DB_USER="hub"
REPO="hub"
SERVICE="team-data-hub"
SEED=false
[[ "${1:-}" == "--seed" ]] && SEED=true

say() { printf "\n\033[1;34m==> %s\033[0m\n" "$*"; }
env_val() { grep -E "^$1=" .env 2>/dev/null | tail -1 | cut -d= -f2- || true; }

# ---------- 0. checks -------------------------------------------------------------------------
[[ -f .env ]] || { echo "Run this from the project folder (where .env is)."; exit 1; }
PROJECT="$(gcloud config get-value project 2>/dev/null)"
[[ -n "$PROJECT" ]] || { echo "No project set. Run: gcloud config set project YOUR_PROJECT_ID"; exit 1; }
PROJECT_NUMBER="$(gcloud projects describe "$PROJECT" --format='value(projectNumber)')"
if [[ "$(gcloud billing projects describe "$PROJECT" --format='value(billingEnabled)')" != "True" ]]; then
  echo "Billing is not enabled on $PROJECT. Link the free-trial billing account first."; exit 1
fi
GITHUB_REPO="$(git remote get-url origin | sed -E 's#(git@github.com:|https://github.com/)##; s#\.git$##')"
IMAGE="$REGION-docker.pkg.dev/$PROJECT/$REPO/app:setup-$(date +%Y%m%d%H%M)"
CONN="$PROJECT:$REGION:$SQL_INSTANCE"
RUNTIME_SA="hub-runtime@$PROJECT.iam.gserviceaccount.com"
SCHEDULER_SA="hub-scheduler@$PROJECT.iam.gserviceaccount.com"
DEPLOYER_SA="hub-deployer@$PROJECT.iam.gserviceaccount.com"
say "Project $PROJECT ($PROJECT_NUMBER), region $REGION, GitHub repo $GITHUB_REPO"

# ---------- 1. turn on the services we use ----------------------------------------------------
say "Enabling APIs (takes a minute the first time)"
gcloud services enable run.googleapis.com sqladmin.googleapis.com secretmanager.googleapis.com \
  artifactregistry.googleapis.com cloudbuild.googleapis.com cloudscheduler.googleapis.com \
  iamcredentials.googleapis.com sts.googleapis.com logging.googleapis.com

# ---------- 2. image registry -----------------------------------------------------------------
say "Artifact Registry"
gcloud artifacts repositories describe "$REPO" --location="$REGION" >/dev/null 2>&1 || \
  gcloud artifacts repositories create "$REPO" --repository-format=docker --location="$REGION" \
    --description="Team Data Hub images"

# ---------- 3. service accounts: one identity per job, least privilege ------------------------
say "Service accounts"
for sa in hub-runtime:"App and jobs at runtime" hub-scheduler:"Triggers pipeline jobs" hub-deployer:"GitHub Actions deploys"; do
  name="${sa%%:*}"; desc="${sa#*:}"
  gcloud iam service-accounts describe "$name@$PROJECT.iam.gserviceaccount.com" >/dev/null 2>&1 || \
    gcloud iam service-accounts create "$name" --display-name="$desc"
done
grant() { gcloud projects add-iam-policy-binding "$PROJECT" --member="serviceAccount:$1" --role="$2" --condition=None --quiet >/dev/null; }
grant "$RUNTIME_SA"   roles/cloudsql.client
grant "$RUNTIME_SA"   roles/secretmanager.secretAccessor
grant "$SCHEDULER_SA" roles/run.invoker
grant "$DEPLOYER_SA"  roles/run.admin
grant "$DEPLOYER_SA"  roles/artifactregistry.writer
gcloud iam service-accounts add-iam-policy-binding "$RUNTIME_SA" \
  --member="serviceAccount:$DEPLOYER_SA" --role=roles/iam.serviceAccountUser --quiet >/dev/null
# Cloud Build (used below to build without Docker on your laptop) runs as the default compute SA
grant "$PROJECT_NUMBER-compute@developer.gserviceaccount.com" roles/cloudbuild.builds.builder
grant "$PROJECT_NUMBER-compute@developer.gserviceaccount.com" roles/artifactregistry.writer

# ---------- 4. managed PostgreSQL -------------------------------------------------------------
say "Cloud SQL PostgreSQL (first time: ~10 minutes, go get tea)"
if ! gcloud sql instances describe "$SQL_INSTANCE" >/dev/null 2>&1; then
  gcloud sql instances create "$SQL_INSTANCE" --database-version=POSTGRES_16 \
    --edition=ENTERPRISE --tier=db-f1-micro --region="$REGION" \
    --storage-size=10GB --storage-auto-increase --backup-start-time=21:00
fi
gcloud sql databases describe "$DB_NAME" --instance="$SQL_INSTANCE" >/dev/null 2>&1 || \
  gcloud sql databases create "$DB_NAME" --instance="$SQL_INSTANCE"

# ---------- 5. secrets ------------------------------------------------------------------------
put_secret() {  # put_secret NAME VALUE   (value via stdin, never on the command line)
  local name="$1" value="$2"
  [[ -z "$value" ]] && { echo "  skip $name (not in .env)"; return; }
  if gcloud secrets describe "$name" >/dev/null 2>&1; then
    printf %s "$value" | gcloud secrets versions add "$name" --data-file=- >/dev/null
  else
    printf %s "$value" | gcloud secrets create "$name" --data-file=- --replication-policy=automatic >/dev/null
  fi
  echo "  stored $name"
}
say "Secrets"
if ! gcloud secrets describe database-url >/dev/null 2>&1; then
  DB_PASS="$(openssl rand -hex 24)"   # hex: no characters that would break the URL
  gcloud sql users create "$DB_USER" --instance="$SQL_INSTANCE" --password="$DB_PASS" >/dev/null 2>&1 || \
    gcloud sql users set-password "$DB_USER" --instance="$SQL_INSTANCE" --password="$DB_PASS" >/dev/null
  # psycopg connects through the Unix socket Cloud Run mounts at /cloudsql/<connection name>
  put_secret database-url "postgresql://$DB_USER:$DB_PASS@/$DB_NAME?host=/cloudsql/$CONN"
  unset DB_PASS
fi
put_secret session-secret       "$(openssl rand -hex 32)"
put_secret finnhub-api-key      "$(env_val FINNHUB_API_KEY)"
put_secret gnews-api-key        "$(env_val GNEWS_API_KEY)"
put_secret google-client-id     "$(env_val GOOGLE_CLIENT_ID)"
put_secret google-client-secret "$(env_val GOOGLE_CLIENT_SECRET)"
put_secret demo-access-code     "$(env_val DEMO_ACCESS_CODE)"

APP_SECRETS="DATABASE_URL=database-url:latest,SESSION_SECRET=session-secret:latest,DEMO_ACCESS_CODE=demo-access-code:latest"
if gcloud secrets describe google-client-id >/dev/null 2>&1; then
  APP_SECRETS="$APP_SECRETS,GOOGLE_CLIENT_ID=google-client-id:latest,GOOGLE_CLIENT_SECRET=google-client-secret:latest"
fi
# Only reference secrets that exist, so a missing optional key can't break the deploy
JOB_SECRETS="DATABASE_URL=database-url:latest"
for pair in FINNHUB_API_KEY=finnhub-api-key GNEWS_API_KEY=gnews-api-key; do
  gcloud secrets describe "${pair#*=}" >/dev/null 2>&1 && JOB_SECRETS="$JOB_SECRETS,$pair:latest"
done

# ---------- 6. build the image in the cloud (no Docker needed locally) ------------------------
say "Building image with Cloud Build"
gcloud builds submit --tag "$IMAGE" .

# ---------- 7. jobs: migrate, then pipeline ---------------------------------------------------
job() {  # job NAME SECRETS ARGS...
  local name="$1" secrets="$2"; shift 2
  gcloud run jobs deploy "$name" --image="$IMAGE" --region="$REGION" \
    --service-account="$RUNTIME_SA" --set-cloudsql-instances="$CONN" --set-secrets="$secrets" \
    --command=python --args="$(IFS=,; echo "$*")" --max-retries=1 --task-timeout=300 --quiet
}
say "Cloud Run jobs"
job migrate         "DATABASE_URL=database-url:latest" scripts/migrate.py
job pipeline-prices "$JOB_SECRETS" scripts/run_pipeline.py all finnhub frankfurter
job pipeline-news   "$JOB_SECRETS" scripts/run_pipeline.py all gnews

if $SEED; then
  say "Creating tables + demo data"
  gcloud run jobs execute migrate --region="$REGION" --wait --args=scripts/migrate.py,--seed
else
  gcloud run jobs execute migrate --region="$REGION" --wait
fi
say "First data fetch"
gcloud run jobs execute pipeline-prices --region="$REGION" --wait || echo "  (check logs: prices job failed)"
gcloud run jobs execute pipeline-news   --region="$REGION" --wait || echo "  (check logs: news job failed)"

# ---------- 8. the website --------------------------------------------------------------------
say "Cloud Run service (the website)"
gcloud run deploy "$SERVICE" --image="$IMAGE" --region="$REGION" \
  --service-account="$RUNTIME_SA" --add-cloudsql-instances="$CONN" \
  --set-secrets="$APP_SECRETS" \
  --set-env-vars="COOKIE_SECURE=true,ENABLE_DEMO_LOGIN=true,LOG_LEVEL=INFO,DB_POOL_MAX=5" \
  --allow-unauthenticated --min-instances=0 --max-instances=3 --memory=512Mi --cpu=1 --quiet
URL="$(gcloud run services describe "$SERVICE" --region="$REGION" --format='value(status.url)')"
gcloud run services update "$SERVICE" --region="$REGION" \
  --update-env-vars="OAUTH_REDIRECT_URI=$URL/auth/callback" --quiet >/dev/null

# ---------- 9. schedules ----------------------------------------------------------------------
schedule() {  # schedule NAME CRON JOB
  local args=(--location="$REGION" --schedule="$2" --time-zone="Asia/Kolkata" --http-method=POST
    --uri="https://run.googleapis.com/v2/projects/$PROJECT/locations/$REGION/jobs/$3:run"
    --oauth-service-account-email="$SCHEDULER_SA")
  if gcloud scheduler jobs describe "$1" --location="$REGION" >/dev/null 2>&1; then
    gcloud scheduler jobs update http "$1" "${args[@]}" --quiet >/dev/null
  else
    gcloud scheduler jobs create http "$1" "${args[@]}" --quiet >/dev/null
  fi
}
say "Cloud Scheduler"
schedule prices-hourly "7 * * * *"     pipeline-prices   # every hour at :07
schedule news-6h       "15 */6 * * *"  pipeline-news     # 4x a day: GNews free tier is ~100 calls/day

# ---------- 10. let GitHub Actions deploy without a stored key --------------------------------
say "Workload Identity Federation for GitHub Actions"
gcloud iam workload-identity-pools describe github --location=global >/dev/null 2>&1 || \
  gcloud iam workload-identity-pools create github --location=global --display-name="GitHub Actions"
gcloud iam workload-identity-pools providers describe github-oidc --location=global \
  --workload-identity-pool=github >/dev/null 2>&1 || \
  gcloud iam workload-identity-pools providers create-oidc github-oidc --location=global \
    --workload-identity-pool=github --issuer-uri="https://token.actions.githubusercontent.com" \
    --attribute-mapping="google.subject=assertion.sub,attribute.repository=assertion.repository" \
    --attribute-condition="assertion.repository=='$GITHUB_REPO'"
gcloud iam service-accounts add-iam-policy-binding "$DEPLOYER_SA" --role=roles/iam.workloadIdentityUser \
  --member="principalSet://iam.googleapis.com/projects/$PROJECT_NUMBER/locations/global/workloadIdentityPools/github/attribute.repository/$GITHUB_REPO" \
  --quiet >/dev/null
PROVIDER="projects/$PROJECT_NUMBER/locations/global/workloadIdentityPools/github/providers/github-oidc"
if command -v gh >/dev/null; then
  gh variable set GCP_PROJECT_ID   --body "$PROJECT"
  gh variable set GCP_REGION       --body "$REGION"
  gh variable set GCP_WIF_PROVIDER --body "$PROVIDER"
  gh variable set GCP_DEPLOYER_SA  --body "$DEPLOYER_SA"
  gh variable set GCP_SQL_CONN     --body "$CONN"
fi

say "Done"
cat <<EOF

  Website:        $URL
  Demo login:     $URL/demo-login   (code = DEMO_ACCESS_CODE from your .env)

  One manual step for Google sign-in:
    console.cloud.google.com -> APIs & Services -> Credentials -> your OAuth client
    -> Authorised redirect URIs -> add:  $URL/auth/callback

  Logs:  console.cloud.google.com/logs  (filter: resource.type="cloud_run_revision")
EOF
