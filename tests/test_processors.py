"""Processor tests: pure parser tests (no DB) + end-to-end raw -> clean tests (with DB)."""
from decimal import Decimal

import pytest
from psycopg.types.json import Jsonb

from app.processors import ParseError, parse_finnhub, parse_frankfurter, parse_gnews, process_pending

# ---------- pure parsers: payload in, rows out ----------------------------------------------


def test_parse_finnhub_valid():
    rows = parse_finnhub({"c": 232.1, "dp": 0.3, "t": 1765900000}, {"symbol": "AAPL"})
    assert rows[0]["symbol"] == "AAPL" and rows[0]["price"] == Decimal("232.1")
    assert rows[0]["as_of"].tzinfo is not None  # always store timezone-aware times


def test_parse_finnhub_unknown_symbol_all_zeros():
    with pytest.raises(ParseError, match="no data"):
        parse_finnhub({"c": 0, "d": None, "dp": None, "t": 0}, {"symbol": "NOPE"})


def test_parse_finnhub_missing_field():
    with pytest.raises(ParseError):
        parse_finnhub({"error": "something"}, {"symbol": "AAPL"})


def test_parse_frankfurter_valid():
    rows = parse_frankfurter({"base": "USD", "date": "2026-12-16", "rates": {"INR": 85.02}}, {})
    assert rows == [{"base": "USD", "quote": "INR", "rate_date": rows[0]["rate_date"],
                     "rate": Decimal("85.02")}]


def test_parse_frankfurter_rejects_zero_rate():
    with pytest.raises(ParseError):
        parse_frankfurter({"base": "USD", "date": "2026-12-16", "rates": {"INR": 0}}, {})


def test_parse_gnews_skips_junk_articles():
    payload = {"articles": [
        {"title": "Good one", "url": "https://news.example/a", "publishedAt": "2026-12-16T10:00:00Z",
         "source": {"name": "Example"}},
        {"title": "", "url": "https://news.example/b"},             # no title
        {"title": "Bad link", "url": "javascript:alert(1)"},        # not http(s)
    ]}
    rows = parse_gnews(payload, {"q": "AAPL"})
    assert [r["title"] for r in rows] == ["Good one"]


# ---------- end to end: raw row -> clean table ------------------------------------------------


def insert_raw(conn, provider, params, payload, status=200):
    return conn.execute(
        """INSERT INTO raw.api_responses (provider, endpoint, request_params, status_code, payload)
           VALUES (%s, 'test', %s, %s, %s) RETURNING id""",
        (provider, Jsonb(params), status, Jsonb(payload) if payload is not None else None),
    ).fetchone()["id"]


def test_process_finnhub_writes_quote_with_lineage(conn):
    raw_id = insert_raw(conn, "finnhub", {"symbol": "TSTA"}, {"c": 10.5, "dp": 1.2, "t": 1765900000})
    process_pending(conn, "finnhub")
    q = conn.execute("SELECT * FROM clean.stock_quotes WHERE symbol = 'TSTA'").fetchone()
    assert q["price"] == Decimal("10.5") and q["raw_id"] == raw_id


def test_reprocessing_same_data_creates_no_duplicates(conn):
    payload = {"c": 10.5, "dp": 1.2, "t": 1765900000}
    insert_raw(conn, "finnhub", {"symbol": "TSTB"}, payload)
    insert_raw(conn, "finnhub", {"symbol": "TSTB"}, payload)  # same quote fetched twice
    process_pending(conn, "finnhub")
    n = conn.execute("SELECT count(*) AS n FROM clean.stock_quotes WHERE symbol = 'TSTB'").fetchone()["n"]
    assert n == 1


def test_bad_row_is_recorded_and_good_rows_still_processed(conn):
    bad = insert_raw(conn, "finnhub", {"symbol": "TSTC"}, {"c": 0, "t": 0})
    failed_fetch = insert_raw(conn, "finnhub", {"symbol": "TSTC"}, None, status=500)
    good = insert_raw(conn, "finnhub", {"symbol": "TSTD"}, {"c": 5, "t": 1765900000})
    counts = process_pending(conn, "finnhub")

    rows = {r["id"]: r for r in conn.execute(
        "SELECT id, processed_at, process_error FROM raw.api_responses WHERE id = ANY(%s)",
        ([bad, failed_fetch, good],))}
    assert "no data" in rows[bad]["process_error"]
    assert "status 500" in rows[failed_fetch]["process_error"]
    assert rows[good]["process_error"] is None
    assert all(r["processed_at"] is not None for r in rows.values())  # nothing left stuck
    assert counts["failed"] >= 2 and counts["processed"] >= 1


def test_processed_rows_are_not_processed_again(conn):
    insert_raw(conn, "frankfurter", {}, {"base": "USD", "date": "2026-12-01", "rates": {"JPY": 150}})
    process_pending(conn, "frankfurter")
    second = process_pending(conn, "frankfurter")
    assert second["processed"] == 0 and second["failed"] == 0
