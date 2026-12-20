# Decision log

## Assumptions
| # | Assumption | Why | Would change if… |
|---|-----------|-----|------------------|
| A1 | Use case: teams at investment/research firms track a watchlist of stocks and FX pairs plus related news | Gives a clear reason to combine 3 providers | Stakeholders name a different domain |
| A2 | A user belongs to exactly one organisation, but can be in several teams within it | Matches how most companies work; keeps org isolation simple | Consultants who work across orgs are needed |
| A3 | Market data (prices, FX, news) is public, so it is stored once and shared; *visibility* is segmented through team watchlists | Avoids storing the same AAPL price 50 times | A provider's licence forbids sharing across orgs |
| A4 | Admin is a global role (`users.is_admin`); Manager/Member are per-team roles | "Admin owns the whole application" in the brief | Org-level admins are needed (then add `org_admin`) |

## Decisions and trade-offs
| # | Decision | Alternatives | Trade-off |
|---|----------|-------------|-----------|
| D1 | PostgreSQL (relational) | MongoDB, DynamoDB | Orgs→teams→users is naturally relational and needs joins; JSONB still lets us store raw API payloads without a fixed shape |
| D2 | Separate `raw` and `clean` Postgres schemas in one DB | Separate DBs, or object storage for raw | One DB is one thing to run and back up; schemas still keep raw and processed data clearly apart |
| D3 | Plain SQL migrations + 40-line runner | Alembic / ORM migrations | Easy to read and explain; no auto-generated or down-migrations |
| D4 | No ORM, raw SQL via psycopg | SQLAlchemy ORM | Fewer abstractions to debug as one developer; queries are visible for review |
| D5 | Constraints in the DB (CHECK, UNIQUE, FK) | Validate only in Python | Bad data is rejected even if app code has a bug |
| D6 | `raw_id` on every clean row | No lineage | Can trace any number on screen back to the API response it came from |

| D7 | Collect and process are separate stages and commands | One script that fetches and parses | Raw data survives a parser bug; each stage is tested and scheduled on its own |
| D8 | Failures are stored as raw rows (status 0 / 4xx, `process_error`) | Raise and abort the run | One bad symbol can't stop the others; the admin page shows what failed and why |
| D9 | Server-rendered pages (FastAPI + Jinja2), no separate React/Next.js frontend | SPA + API | One codebase, one deployable, no CORS or token handling; trade-off: less interactive UI |
| D10 | Invite-only Google sign-in (email must exist in `users`) | Anyone with Google can sign up | Org data isn't exposed to strangers; trade-off: an admin/manager must add people first |
| D11 | Demo login for assessors, limited to seeded `*.example.com` users, behind an access code | Ask assessors for their Google emails | Assessors can switch roles instantly; trade-off: a shared secret exists, so it's documented as a limitation and can be turned off |
| D12 | Permissions as pure functions, checked in every route; roles re-read from the DB on every request | Store roles in the session cookie | Easy to test; a role change applies immediately; trade-off: 1 extra query per request |
| D13 | Managers may add Members (and invite new emails into their own org) but not Managers | Only admins add people | Teams can self-serve onboarding without giving managers power across orgs |
| D14 | Bundle CSS/JS in `app/static` instead of a CDN | CDN links | No runtime dependency on a third party; the files can't change under us |
| D15 | Connection pool (psycopg_pool) in the web app | New connection per request | Saves ~50-100 ms per request against a cloud DB |

| D16 | Google Cloud instead of Azure | Azure (first choice) | Azure for Students couldn't verify my university ID; I emailed the team on 18 Dec, had no reply by the deadline, so I used GCP (allowed by the brief) |
| D17 | Cloud Run (service + jobs) + Cloud SQL, no VMs or Kubernetes | VM, GKE | Nothing to patch, scales to zero when idle, one Docker image for app and jobs; trade-off: cold start of ~1-2 s after idle |
| D18 | Workload Identity Federation for CI deploys | Service-account JSON key in GitHub secrets | No long-lived key to leak or rotate; trade-off: more setup commands (scripted in `infra/gcp_setup.sh`) |
| D19 | Secrets in Secret Manager, injected as env vars | Env vars typed in the console | Versioned, access-controlled, never in the repo or image |
| D20 | Two schedules: prices hourly, news every 6 h | One schedule for everything | GNews free tier is ~100 requests/day; 5 symbols x 24 runs would exceed it |
| D21 | Migrate job runs before each deploy | Run migrations at app start-up | Several app instances starting at once would race on migrations; a failed migration stops the deploy before new code goes live |
| D22 | Exact version pins + pip-audit in CI | Loose `==1.*` pins | The scan caught known CVEs in my first pins (starlette, authlib); exact pins make builds repeatable |

## Indexes (and why)
- `team_memberships (user_id)`: every page load asks "which teams is this user in?"
- `watchlist_items (kind, symbol)`: processors ask "which teams track MSFT?"
- `raw.api_responses (provider, fetched_at) WHERE processed_at IS NULL`: a partial index, so it stays small and only covers the rows still waiting to be processed
- `clean.news_articles (symbol, published_at DESC)`: "latest news for AAPL"
- The primary keys on `stock_quotes (symbol, as_of)` and `fx_rates (base, quote, rate_date)` already serve "latest price for X"

## Questions and communication with stakeholders
- **18 Dec:** emailed the hiring team (as the brief asks, by Day 2) that Azure for Students couldn't verify my university ID, and asked whether GCP or AWS would be acceptable. No reply by the deadline, so I proceeded with GCP (allowed by the brief); see D16.
- I chose not to ask about things the brief leaves to the candidate (users, use case, providers) and documented my assumptions (A1–A4) instead.
- Questions I'd ask before version 2 are in `docs/ai-log.md`.
