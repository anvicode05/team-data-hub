# Operating the system as one developer

## Usage assumptions (3,000 users)
| Assumption | Value | Effect on design |
|---|---|---|
| Registered users | 3,000 across ~20 organisations, ~150 teams (~20 people per team) | relational model with indexes on memberships |
| Daily active | ~30% (900), mostly 09:00–12:00 IST | peak ~150 concurrent sessions |
| Page views | ~10 per active user per day, so ~9,000/day, peak ~5 requests/s | one small Cloud Run instance is enough; allow up to 3 |
| Distinct symbols | ~500 (each team ≤ 50) | fetched once per symbol, not once per team |
| Freshness | prices hourly, news every 6 h | fits Finnhub's free 60 calls/min; news needs a paid GNews plan at this scale |
| Data growth | ~12k quotes/day, raw JSON ~1 KB each, so ~4 GB/year raw | needs a raw-data retention policy (see limitations) |

## Monitoring
- **Logs:** every request, fetch and processing step writes one JSON line (`severity`, `message`, plus fields such as `provider`, `user_id`, `status`, `ms`). In Cloud Logging, filter e.g.
  `resource.type="cloud_run_revision" AND jsonPayload.provider="finnhub" AND severity>=WARNING`.
- **Admin page:** "Data pipeline (last 24 h)" shows calls, fetch failures, rejected rows, pending rows and last fetch per provider, plus the latest errors.
- **Health check:** `GET /health` checks the app *and* the database. The CI deploy runs it as a smoke test.
- **Cost:** a budget alert at ₹1,000 (50/90/100%) on the billing account.
- **To add next:** an uptime check on `/health` and a log-based alert when `pipeline` logs `provider run failed`, or when no `fetched` line appears for 2 hours (evaluation case 13).

## Maintenance
- **Code changes:** push to `main`. CI runs tests, gitleaks and pip-audit, builds the image, runs the `migrate` job, deploys, updates the pipeline jobs and smoke-tests `/health`. A failed migration stops the deploy before new code goes live.
- **Schema changes:** add `db/migrations/00N_*.sql`; never edit an applied one.
- **Dependencies:** exact pins in `requirements.txt`; pip-audit fails the build when a new CVE is published, which is the cue to upgrade.
- **Rollback:** Cloud Run keeps old revisions. `gcloud run services update-traffic team-data-hub --to-revisions=REVISION=100 --region asia-south1`.
- **Backups:** Cloud SQL automated daily backups (21:00 UTC).
- **Tear down:** `./infra/gcp_teardown.sh` after the assessment period.

## Troubleshooting
| Symptom | First check | Likely cause |
|---|---|---|
| Dashboard shows "No data yet" | admin page, pipeline table | job not running (Cloud Scheduler page), invalid symbol (case 12), or provider errors |
| Prices look stale | `last_fetch` on the admin page | weekend or market closed; scheduler paused; API key expired (HTTP 401/403 in errors) |
| Users get 403 | logs: `message="forbidden"` with `user_id`, `path` | not a member of that team (working as designed) or a wrong membership |
| "has not been invited" | `users` table | email not added, or different capitalisation in Google (we lower-case) |
| Site errors / 500 | Cloud Run logs, `severity>=ERROR` | DB unreachable (check `/health`), missing secret after a manual change |
| Deploy failed | GitHub → Actions → the red step | failing test, new CVE from pip-audit, or migration error |

## Main limitations
- **No retention policy** for `raw.api_responses`: it grows forever. Plan: delete processed raw rows older than 90 days in a scheduled job.
- **No rate limiting** in collectors: at ~500 symbols, Finnhub's 60 calls/min needs throttling.
- **GNews free tier (~100 calls/day)** can't cover many symbols. Searching by ticker is also imprecise (case 15).
- **Shared-core database** (db-f1-micro): not covered by Cloud SQL's SLA. Fine for a demo, too small for 3,000 users.
- **A pipeline run where everything fails still exits 0** (case 13).
- **One region, no high availability:** a regional outage means downtime.

## Estimated monthly cost for 3,000 users (USD, list prices, approximate)
| Service | Choice at 3,000 users | ~$/month |
|---|---|---|
| Cloud SQL PostgreSQL | db-g1-small (1.7 GB RAM) + 20 GB SSD + backups | ~30 |
| Cloud Run (website) | min 1 instance to avoid cold starts, max 3 | ~10–15 |
| Cloud Run Jobs + Scheduler | 24 + 4 short runs/day; 3 scheduler jobs (free tier) | ~1 |
| Artifact Registry, Secret Manager, Logging | small volumes, mostly within free tiers | ~1–2 |
| **Total on Google Cloud** | | **~45–50 (~₹4,000)** |
| GNews paid plan (outside GCP) | needed for ~500 symbols | extra |

The current demo setup (db-f1-micro, Cloud Run scaling to zero) costs roughly $10–12/month, mostly the database. Shared-core prices are about $8 (db-f1-micro) and $26 (db-g1-small) a month in us-central1; Mumbai is slightly higher.

**One idea to cut cost:** the database is ~70% of the bill. For this read-heavy workload, cache each team's dashboard query for 5 minutes in the app (the data changes hourly anyway). That lets db-f1-micro or db-g1-small handle far more users before upgrading.

## Response time
Measure with: `for i in 1 2 3 4 5; do curl -o /dev/null -s -w "%{time_total}\n" https://team-data-hub-3c7gwixu3q-el.a.run.app/health; done`
Request logs also include `ms` per request.

| Measurement | Result |
|---|---|
| First request after idle (cold start) | 1.10s |
| Warm `/health` | 0.08-0.12 |
|| Warm team dashboard (`ms` in logs) | ~32 ms server time (`/teams/1`) |

**One idea to improve it:** set `--min-instances=1` to remove cold starts (about +$10/month), and add the dashboard cache above.
