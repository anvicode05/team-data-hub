"""Shared test setup: every test session starts from a freshly migrated + seeded DB.

Point TEST_DATABASE_URL at a throwaway database. It gets wiped.
"""
import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from dotenv import load_dotenv  # noqa: E402
load_dotenv()

TEST_URL = os.environ.get("TEST_DATABASE_URL")
if not TEST_URL:
    pytest.exit("Set TEST_DATABASE_URL to a throwaway Postgres database", returncode=2)
os.environ["DATABASE_URL"] = TEST_URL  # make app.db use the test DB

from app.db import get_conn  # noqa: E402
from scripts.migrate import migrate  # noqa: E402


@pytest.fixture(scope="session", autouse=True)
def fresh_db():
    with get_conn() as conn:
        conn.execute("DROP SCHEMA IF EXISTS raw CASCADE")
        conn.execute("DROP SCHEMA IF EXISTS clean CASCADE")
        conn.execute("DROP SCHEMA public CASCADE")
        conn.execute("CREATE SCHEMA public")
    migrate(seed=True)


@pytest.fixture
def conn():
    """A connection whose changes are rolled back after each test."""
    c = get_conn()
    yield c
    c.rollback()
    c.close()
