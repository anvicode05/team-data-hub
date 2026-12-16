"""Database connection helper.

One place that knows how to connect. Everything else calls get_conn().
DATABASE_URL comes from the environment (a .env file locally, a secret in the cloud),
so no credentials ever live in the code.
"""
import os

import psycopg
from psycopg.rows import dict_row
from dotenv import load_dotenv

load_dotenv()


def database_url() -> str:
    url = os.environ.get("DATABASE_URL")
    if not url:
        raise RuntimeError("DATABASE_URL is not set. Copy .env.example to .env and fill it in.")
    return url


def get_conn() -> psycopg.Connection:
    # dict_row -> each row comes back as {"column": value}, easier to pass to templates
    return psycopg.connect(database_url(), row_factory=dict_row)
