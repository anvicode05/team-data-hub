# Team Data Hub: Market Watch

Teams track a watchlist of stocks and currency pairs. The hub collects prices (Finnhub), FX rates (Frankfurter) and news (GNews), stores the raw responses, cleans them, and shows each team its own dashboard. Access is segmented by organisation → team → user, with Admin / Manager / Member roles.

## Deployment (Google Cloud, Mumbai region)
```
GitHub push ─► GitHub Actions: tests ─► gitleaks + pip-audit ─► build image ─► migrate ─► deploy
                                                                      │
          Cloud Scheduler ─(hourly / 6-hourly)─► Cloud Run Jobs ──────┤  same Docker image
          (pipeline-prices, pipeline-news)       (collect + process)  │
                                                                      ▼
   users ─► Cloud Run service (website) ──► Cloud SQL PostgreSQL ◄── Secret Manager (keys, DB URL)
                     │
                     └─► stdout JSON logs ─► Cloud Logging
```
- First-time setup: `./infra/gcp_setup.sh --seed` (needs `gcloud` logged in and billing on). Safe to re-run without `--seed`.
- After that, every push to `main` deploys automatically if tests and scans pass.
- GitHub authenticates to Google with Workload Identity Federation: no service-account key is stored anywhere.
- Tear down after the assessment: `./infra/gcp_teardown.sh`.

## Run locally
```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
cp .env.example .env                  # fill in DATABASE_URL, SESSION_SECRET, keys
createdb datahub && createdb datahub_test
python scripts/migrate.py --seed      # tables + demo data
python scripts/run_pipeline.py all    # fetch real data once
uvicorn app.main:app --reload         # http://localhost:8000
pytest -v
```

## Roles and permissions
| Action                                   | Admin | Manager (own team)    | Member |
|------------------------------------------|:-----:|:---------------------:|:------:|
| View a team dashboard                    | all   | own teams             | own    |
| Add / remove watchlist symbols           | yes   | yes                   | no     |
| Add / remove Members of a team           | yes   | yes, own org only     | no     |
| Make someone a Manager                   | yes   | no                    | no     |
| Create orgs, teams, users; set admins    | yes   | no                    | no     |
| See pipeline health and raw-data errors  | yes   | no                    | no     |

Rules live in `app/permissions.py` (pure functions) and are checked in every route in `app/main.py`.

## Sign-in
- **Google** (OpenID Connect) for real users. Access is invite-only: the Google email must already be in `users`.
- **Demo accounts** for assessors: `/demo-login`, the seeded `*.example.com` users only, protected by `DEMO_ACCESS_CODE`. It can be switched off with `ENABLE_DEMO_LOGIN=false`.

## Layout
```
app/main.py          routes: who are you -> may you -> do it
app/auth.py          Google sign-in, demo login, sessions
app/permissions.py   role rules (pure functions)
app/repo.py          every SQL query the website runs
app/validation.py    input allow-lists
app/collectors/      one file per data provider (fetch -> raw)
app/processors.py    raw -> clean
app/templates/       HTML (Jinja2, auto-escaped)
app/static/          Pico CSS + Chart.js, bundled (no CDN)
db/migrations/       numbered SQL files
db/seed.sql          demo orgs, teams, users, watchlists
db/queries.sql       example JOIN / aggregate queries
scripts/             migrate.py, run_pipeline.py
tests/               54 tests: schema, collectors, processors, permissions, web
docs/                decision log
```
