# Team Data Hub: Market Watch

Teams at investment and research firms each keep a watchlist of stocks and currency pairs. The hub collects **stock prices (Finnhub)**, **exchange rates (Frankfurter)** and **news (GNews)** on a schedule, stores the raw responses, cleans them, and shows every team its own dashboard. Access is segmented by **organisation → team → user**, with **Admin / Manager / Member** roles.

**Live:** https://team-data-hub-3c7gwixu3q-el.a.run.app

## Sign-in for assessors
| Role | How | What to try |
|---|---|---|
| Member | `/demo-login` → **Meera Member** | sees only Equities; open `/teams/3` → *Access denied* |
| Manager | `/demo-login` → **Manoj Manager** | add/remove symbols (try `TSLA`, then `<script>`), add a member |
| Admin | `/demo-login` → **Asha Admin** | **Admin** page: pipeline health, orgs, teams, users |
| Google sign-in | **Sign in with Google** | works for invited emails; anyone else sees "not invited" |

The demo **access code is in the submission email**. It's not in this public repo.

## Architecture
```mermaid
flowchart LR
  subgraph GitHub
    push[git push] --> ci[Actions: pytest + gitleaks + pip-audit]
    ci -->|main only| build[build image]
  end
  build --> ar[(Artifact Registry)]
  ar --> mig[Cloud Run Job: migrate]
  ar --> web[Cloud Run: website]
  ar --> jobs[Cloud Run Jobs: pipeline-prices / pipeline-news]
  sched[Cloud Scheduler<br/>hourly / 6-hourly] --> jobs
  jobs -->|collect| apis[Finnhub · Frankfurter · GNews]
  jobs -->|raw → clean| db[(Cloud SQL PostgreSQL<br/>schemas: public · raw · clean)]
  mig --> db
  web --> db
  users[Users] -->|Google sign-in / demo| web
  sm[Secret Manager] -.-> web & jobs & mig
  web & jobs -.->|JSON logs| logs[Cloud Logging]
```
One Docker image runs both the website and the jobs. Collection, processing and presentation are separate, independently tested stages:
`collectors/` (fetch → `raw.api_responses`) → `processors.py` (validate → `clean.*`) → `main.py` + `repo.py` (permission-checked queries → pages).

## Data model
```mermaid
erDiagram
  organisations ||--o{ teams : has
  organisations ||--o{ users : employs
  users ||--o{ team_memberships : "is in"
  teams ||--o{ team_memberships : "has"
  teams ||--o{ watchlist_items : tracks
  raw_api_responses ||--o{ clean_stock_quotes : "raw_id"
  raw_api_responses ||--o{ clean_fx_rates : "raw_id"
  raw_api_responses ||--o{ clean_news_articles : "raw_id"
  team_memberships { bigint team_id PK; bigint user_id PK; text role "manager|member" }
  users { bigint id PK; text email UK; bigint org_id FK; bool is_admin }
  watchlist_items { bigint id PK; bigint team_id FK; text kind "stock|fx"; text symbol }
  raw_api_responses { bigint id PK; text provider; jsonb payload; int status_code; timestamptz processed_at; text process_error }
```
- **Why PostgreSQL:** organisations → teams → users is relational and needs joins and constraints. JSONB still stores raw API payloads of any shape, so a NoSQL store wasn't needed.
- **Raw vs clean:** separate Postgres schemas. Raw rows are never edited; every clean row keeps `raw_id` (lineage).
- **Segmentation:** market data is public, so it's stored once. Visibility is segmented via `team_memberships` → `watchlist_items`, checked in every route (`app/permissions.py`).
- **Indexes:** `team_memberships(user_id)` (every page load), `watchlist_items(kind, symbol)`, a partial index on unprocessed raw rows, and `news_articles(symbol, published_at DESC)`. The primary keys `(symbol, as_of)` and `(base, quote, rate_date)` serve "latest value" lookups. Reasons are in `docs/decision-log.md`.
- **Schema:** `db/migrations/*.sql`. **Seed:** `db/seed.sql`. **Example JOIN/aggregate queries:** `db/queries.sql`.

## Roles and permissions
| Action | Admin | Manager (own team) | Member |
|---|:-:|:-:|:-:|
| View a team dashboard | all | own teams | own |
| Add / remove watchlist symbols | yes | yes | no |
| Add / remove Members | yes | yes, own org only | no |
| Make someone a Manager | yes | no | no |
| Create orgs, teams, users; set admins | yes | no | no |
| Pipeline health and raw-data errors | yes | no | no |

## Run locally
```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
cp .env.example .env                  # fill in DATABASE_URL, SESSION_SECRET, API keys
createdb datahub && createdb datahub_test
python scripts/migrate.py --seed      # tables + demo data
python scripts/run_pipeline.py all    # fetch real data once
uvicorn app.main:app --reload         # http://localhost:8000
```

## Tests and evaluation
- `pytest`: 54 tests covering the schema rules, collectors (with fake HTTP), processors, permissions, and end-to-end role and data separation through real HTTP requests.
- `python scripts/run_evaluation.py`: 16 evaluation cases with expected vs actual results, including 5 known weaknesses, written to `docs/evaluation.md`.

## Deployment (Google Cloud, Mumbai)
- First time: `./infra/gcp_setup.sh --seed` creates Artifact Registry, Cloud SQL, Secret Manager entries, Cloud Run service and jobs, Cloud Scheduler and Workload Identity Federation. It's safe to re-run without `--seed`.
- Then every push to `main` deploys automatically (`.github/workflows/ci.yml`): tests → secret scan + dependency scan → build → migrate → deploy → smoke test. No cloud keys are stored in GitHub.
- Tear down: `./infra/gcp_teardown.sh`.

## Documents
| File | Contents |
|---|---|
| `docs/decision-log.md` | assumptions, decisions and trade-offs, indexes, stakeholder communication |
| `docs/evaluation.md` | 16 evaluation cases, expected vs actual |
| `docs/safety.md` | secrets, input validation, untrusted data, access control |
| `docs/operations.md` | usage assumptions, monitoring, maintenance, troubleshooting, limitations, cost for 3,000 users |
| `docs/ai-log.md` | Part C: AI working log and reflection |

## Known limitations
No retention policy for raw data; no collector rate limiting; ticker-based news search is imprecise; a scheduled run where every call fails still exits 0; single region, shared-core database (no SLA). Details and fixes are in `docs/operations.md` and `docs/evaluation.md`.

## How AI was used
I built this with Claude as a pair-programmer and tutor: planning from the brief, writing and testing code step by step, and scripting the cloud setup. I reviewed and ran every step myself. Where it was wrong and how I caught it is in `docs/ai-log.md`.
