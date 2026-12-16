"""Tiny migration runner: applies db/migrations/*.sql in filename order, once each.

Why not Alembic? For one developer writing plain SQL, a 40-line runner is easier to
read, debug and explain. Trade-off: no auto-generated migrations or down-migrations.

Usage:
    python scripts/migrate.py            # apply pending migrations
    python scripts/migrate.py --seed     # ...then load db/seed.sql (wipes data!)
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app.db import get_conn  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
MIGRATIONS = ROOT / "db" / "migrations"
SEED = ROOT / "db" / "seed.sql"


def migrate(seed: bool = False) -> list[str]:
    applied_now = []
    with get_conn() as conn:
        # Bookkeeping table: which files have already run.
        conn.execute(
            "CREATE TABLE IF NOT EXISTS schema_migrations ("
            " filename TEXT PRIMARY KEY, applied_at TIMESTAMPTZ NOT NULL DEFAULT now())"
        )
        done = {r["filename"] for r in conn.execute("SELECT filename FROM schema_migrations")}

        for path in sorted(MIGRATIONS.glob("*.sql")):
            if path.name in done:
                continue
            # Each file runs inside a transaction: all of it applies, or none of it.
            with conn.transaction():
                conn.execute(path.read_text())
                conn.execute("INSERT INTO schema_migrations (filename) VALUES (%s)", (path.name,))
            applied_now.append(path.name)
            print(f"applied {path.name}")

        if seed:
            with conn.transaction():
                conn.execute(SEED.read_text())
            print("seed data loaded")

    if not applied_now:
        print("no pending migrations")
    return applied_now


if __name__ == "__main__":
    migrate(seed="--seed" in sys.argv)
