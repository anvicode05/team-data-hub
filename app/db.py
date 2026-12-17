"""Database connection helpers.

get_conn()  -> one new connection. Used by scripts and tests.
get_pool()  -> a shared pool of open connections for the web app. Opening a new TLS
               connection to a cloud database costs ~50-100 ms, so we reuse them.

DATABASE_URL comes from the environment (a .env file locally, a secret in the cloud),
so no credentials ever live in the code.
"""
import os

import psycopg
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool
from dotenv import load_dotenv

load_dotenv()

_pool: ConnectionPool | None = None


def database_url() -> str:
    url = os.environ.get("DATABASE_URL")
    if not url:
        raise RuntimeError("DATABASE_URL is not set. Copy .env.example to .env and fill it in.")
    return url


def get_conn() -> psycopg.Connection:
    # dict_row -> each row comes back as {"column": value}, easier to pass to templates
    return psycopg.connect(database_url(), row_factory=dict_row)


def get_pool() -> ConnectionPool:
    global _pool
    if _pool is None:
        _pool = ConnectionPool(
            database_url(),
            min_size=1,
            max_size=int(os.environ.get("DB_POOL_MAX", "10")),
            kwargs={"row_factory": dict_row},
            open=True,
        )
    return _pool
