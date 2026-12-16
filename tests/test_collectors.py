"""Collector tests. No real network calls: httpx.MockTransport plays the API.

Why fake it? Real APIs are slow, rate-limited, need keys (not available in CI), and their
data changes every minute, so a test against them can't have a fixed expected answer.
"""
import httpx
import pytest

from app.collectors import finnhub, frankfurter, gnews


def mock_client(handler):
    """An httpx.Client whose every request goes to `handler(request)` instead of the internet."""
    return httpx.Client(transport=httpx.MockTransport(handler))


@pytest.fixture(autouse=True)
def fake_keys(monkeypatch):
    monkeypatch.setenv("FINNHUB_API_KEY", "test-secret-key")
    monkeypatch.setenv("GNEWS_API_KEY", "test-secret-key")


def raw_rows(conn, ids):
    return conn.execute("SELECT * FROM raw.api_responses WHERE id = ANY(%s) ORDER BY id", (ids,)).fetchall()


def test_finnhub_fetches_each_watchlist_symbol_once(conn):
    seen = []

    def handler(request):
        seen.append(request.url.params["symbol"])
        return httpx.Response(200, json={"c": 100.0, "dp": 1.0, "t": 1765900000})

    ids = finnhub.collect(conn, mock_client(handler))
    # Seed watchlists: AAPL, INFY, MSFT (Acme) + MSFT, NVDA (Globex) -> MSFT fetched once
    assert sorted(seen) == ["AAPL", "INFY", "MSFT", "NVDA"]
    assert len(ids) == 4


def test_api_key_is_sent_but_never_stored(conn):
    def handler(request):
        assert request.url.params["token"] == "test-secret-key"  # it IS sent to the API
        return httpx.Response(200, json={"c": 1, "t": 1})

    ids = finnhub.collect(conn, mock_client(handler))
    for row in raw_rows(conn, ids):
        assert "token" not in row["request_params"]
        assert "test-secret-key" not in str(row)  # nowhere in the stored row


def test_http_error_is_stored_not_raised(conn):
    ids = finnhub.collect(conn, mock_client(lambda r: httpx.Response(429, json={"error": "limit"})))
    rows = raw_rows(conn, ids)
    assert all(r["status_code"] == 429 and r["error"] == "HTTP 429" for r in rows)


def test_network_failure_is_stored_with_status_zero(conn):
    def handler(request):
        raise httpx.ConnectError("connection refused")

    ids = gnews.collect(conn, mock_client(handler))
    rows = raw_rows(conn, ids)
    assert rows and all(r["status_code"] == 0 and "ConnectError" in r["error"] for r in rows)


def test_non_json_body_is_stored_with_error(conn):
    ids = frankfurter.collect(conn, mock_client(lambda r: httpx.Response(200, text="<html>oops")))
    row = raw_rows(conn, ids)[0]
    assert row["payload"] is None and row["error"].startswith("non-JSON")


def test_frankfurter_groups_pairs_by_base(conn):
    calls = []

    def handler(request):
        calls.append(dict(request.url.params))
        return httpx.Response(200, json={"base": "x", "date": "2026-12-16", "rates": {}})

    frankfurter.collect(conn, mock_client(handler))
    # Seed: USD/INR and EUR/INR -> two calls, one per base currency
    assert sorted(c["base"] for c in calls) == ["EUR", "USD"]


def test_missing_key_fails_loudly(conn, monkeypatch):
    monkeypatch.delenv("FINNHUB_API_KEY")
    with pytest.raises(RuntimeError, match="FINNHUB_API_KEY"):
        finnhub.collect(conn, mock_client(lambda r: httpx.Response(200, json={})))
