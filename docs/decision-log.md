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

## Indexes (and why)
- `team_memberships (user_id)`: every page load asks "which teams is this user in?"
- `watchlist_items (kind, symbol)`: processors ask "which teams track MSFT?"
- `raw.api_responses (provider, fetched_at) WHERE processed_at IS NULL`: a partial index, so it stays small and only covers the rows still waiting to be processed
- `clean.news_articles (symbol, published_at DESC)`: "latest news for AAPL"
- The primary keys on `stock_quotes (symbol, as_of)` and `fx_rates (base, quote, rate_date)` already serve "latest price for X"

## Questions sent to stakeholders
_(paste the email and their replies here)_
