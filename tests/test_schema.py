"""Tests that the database itself enforces our rules (not just the app code)."""
import psycopg
import pytest

from scripts.migrate import migrate

# The same query as Q1 in db/queries.sql, with the user id as a parameter.
VISIBLE_STOCKS = """
SELECT DISTINCT w.symbol
FROM team_memberships tm
JOIN watchlist_items w ON w.team_id = tm.team_id AND w.kind = 'stock'
WHERE tm.user_id = %s
ORDER BY w.symbol
"""


def symbols_for(conn, user_id):
    return [r["symbol"] for r in conn.execute(VISIBLE_STOCKS, (user_id,))]


def test_migrations_are_idempotent():
    assert migrate() == []  # running again applies nothing


def test_raw_and_clean_are_separate_schemas(conn):
    rows = conn.execute(
        "SELECT table_schema, table_name FROM information_schema.tables "
        "WHERE table_schema IN ('raw', 'clean')"
    ).fetchall()
    schemas = {r["table_schema"] for r in rows}
    assert schemas == {"raw", "clean"}


def test_acme_member_sees_only_own_team_symbols(conn):
    # Meera (id 3) is in Acme / Equities only
    assert symbols_for(conn, 3) == ["AAPL", "INFY", "MSFT"]


def test_globex_member_cannot_see_acme_symbols(conn):
    # Arjun (id 6) is in Globex / Tech Research
    visible = symbols_for(conn, 6)
    assert "AAPL" not in visible and "INFY" not in visible
    assert visible == ["MSFT", "NVDA"]


def test_duplicate_quote_is_rejected(conn):
    conn.execute(
        "INSERT INTO clean.stock_quotes (symbol, as_of, price) VALUES ('TEST', '2026-01-01', 1)"
    )
    with pytest.raises(psycopg.errors.UniqueViolation):
        conn.execute(
            "INSERT INTO clean.stock_quotes (symbol, as_of, price) VALUES ('TEST', '2026-01-01', 2)"
        )


def test_invalid_role_is_rejected(conn):
    with pytest.raises(psycopg.errors.CheckViolation):
        conn.execute("INSERT INTO team_memberships (team_id, user_id, role) VALUES (3, 1, 'owner')")


def test_mixed_case_email_is_rejected(conn):
    with pytest.raises(psycopg.errors.CheckViolation):
        conn.execute("INSERT INTO users (email) VALUES ('Someone@Example.com')")


def test_negative_price_is_rejected(conn):
    with pytest.raises(psycopg.errors.CheckViolation):
        conn.execute(
            "INSERT INTO clean.stock_quotes (symbol, as_of, price) VALUES ('X', now(), -5)"
        )
