# Team Data Hub: Market Watch

Teams track a watchlist of stocks and currency pairs. The hub collects prices (Finnhub), FX rates (Frankfurter) and news (GNews), stores the raw responses, cleans them, and shows each team its own dashboard.

> Work in progress. Sections on architecture, deployment and the cloud are added as they're built.

## Run locally (so far)
```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env              # set DATABASE_URL
createdb datahub && createdb datahub_test
python scripts/migrate.py --seed  # create tables + demo data
psql datahub -f db/queries.sql    # try the example queries

TEST_DATABASE_URL=postgresql://localhost/datahub_test pytest
```

## Layout
```
app/            application code (db connection so far)
db/migrations/  numbered SQL files, applied in order
db/seed.sql     demo orgs, teams, users, watchlists
db/queries.sql  example JOIN / aggregate queries
scripts/        migrate.py
tests/          pytest
docs/           decision log
```
