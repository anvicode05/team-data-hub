"""Evaluation cases: run each scenario against a fresh test database and record expected vs actual.

    TEST_DATABASE_URL=... python scripts/run_evaluation.py      # writes docs/evaluation.md

Unlike unit tests (which must all pass), evaluation cases also document where the system is
WEAK: those are expected to show a gap, and the "why" column explains it.
"""
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ["DATABASE_URL"] = os.environ["TEST_DATABASE_URL"]
os.environ.update({"SESSION_SECRET": "e" * 40, "COOKIE_SECURE": "false", "ENABLE_DEMO_LOGIN": "true",
                   "DEMO_ACCESS_CODE": "eval-code", "FINNHUB_API_KEY": "k", "GNEWS_API_KEY": "k"})

from fastapi.testclient import TestClient  # noqa: E402

from app import repo  # noqa: E402
from app.collectors import finnhub  # noqa: E402
from app.db import get_conn  # noqa: E402
from app.main import app  # noqa: E402
from app.processors import process_pending  # noqa: E402
from scripts import run_pipeline  # noqa: E402
from scripts.migrate import migrate  # noqa: E402

MEMBER, MANAGER, GLOBEX = 3, 2, 6
EQUITIES, TECH = 1, 3
results = []


def case(n, scenario, expected, kind="pass"):
    """Decorator: run fn() -> (actual_text, ok_bool, why) and record it."""
    def wrap(fn):
        try:
            actual, ok, why = fn()
        except Exception as exc:  # an evaluation case crashing is itself a result
            actual, ok, why = f"crashed: {type(exc).__name__}: {exc}", False, "unexpected error"
        results.append((n, scenario, expected, actual, ok, kind, why))
        return fn
    return wrap


def client_as(uid):
    c = TestClient(app, follow_redirects=False)
    c.post("/demo-login", data={"user_id": uid, "access_code": "eval-code"})
    return c


def mock(handler):
    return httpx.Client(transport=httpx.MockTransport(handler))


def fresh_db():
    with get_conn() as conn:
        conn.execute("DROP SCHEMA IF EXISTS raw CASCADE; DROP SCHEMA IF EXISTS clean CASCADE;"
                     "DROP SCHEMA public CASCADE; CREATE SCHEMA public;")
    migrate(seed=True)


fresh_db()

# ---------------- cases where the system should behave correctly ----------------------------

@case(1, "Member opens own team dashboard", "200, own symbols shown")
def _():
    r = client_as(MEMBER).get(f"/teams/{EQUITIES}")
    ok = r.status_code == 200 and "AAPL" in r.text
    return f"{r.status_code}, AAPL shown={'AAPL' in r.text}", ok, ""


@case(2, "Member types another organisation's team URL", "403, no data leaked")
def _():
    r = client_as(MEMBER).get(f"/teams/{TECH}")
    return f"{r.status_code}, NVDA in page={'NVDA' in r.text}", r.status_code == 403 and "NVDA" not in r.text, ""


@case(3, "Manager edits a team they don't manage", "403")
def _():
    r = client_as(MANAGER).post(f"/teams/{TECH}/watchlist", data={"kind": "stock", "symbol": "TSLA"})
    return str(r.status_code), r.status_code == 403, ""


@case(4, "Manager deletes another team's item by guessing its id (IDOR)", "item not deleted")
def _():
    with get_conn() as c:
        nvda = c.execute("SELECT id FROM watchlist_items WHERE team_id=%s AND symbol='NVDA'", (TECH,)).fetchone()["id"]
    client_as(MANAGER).post(f"/teams/{EQUITIES}/watchlist/{nvda}/delete")
    with get_conn() as c:
        still = c.execute("SELECT 1 FROM watchlist_items WHERE id=%s", (nvda,)).fetchone() is not None
    return f"item still exists={still}", still, ""


@case(5, "Script injection as a symbol: <script>alert(1)</script>", "rejected, nothing stored")
def _():
    client_as(MANAGER).post(f"/teams/{EQUITIES}/watchlist", data={"kind": "stock", "symbol": "<script>alert(1)</script>"})
    with get_conn() as c:
        stored = c.execute("SELECT 1 FROM watchlist_items WHERE symbol ILIKE '%%script%%'").fetchone() is not None
    return f"stored={stored}", not stored, ""


@case(6, "Same quote fetched twice", "stored once")
def _():
    payload = {"c": 101.5, "dp": 0.5, "t": 1766000000}
    with get_conn() as c:
        finnhub.collect(c, mock(lambda r: httpx.Response(200, json=payload)))
        finnhub.collect(c, mock(lambda r: httpx.Response(200, json=payload)))
        process_pending(c, "finnhub")
        n = c.execute("SELECT count(*) n FROM clean.stock_quotes WHERE price=101.5 AND symbol='AAPL'").fetchone()["n"]
        c.commit()
    return f"{n} row(s)", n == 1, ""


@case(7, "Provider is down (connection refused)", "failure stored with reason, no crash")
def _():
    def boom(r):
        raise httpx.ConnectError("refused")
    with get_conn() as c:
        ids = finnhub.collect(c, mock(boom))
        rows = c.execute("SELECT status_code, error FROM raw.api_responses WHERE id = ANY(%s)", (ids,)).fetchall()
        c.commit()
    ok = rows and all(r["status_code"] == 0 and "ConnectError" in r["error"] for r in rows)
    return f"{len(rows)} rows, status 0, error recorded", bool(ok), ""


@case(8, "Unknown ticker: Finnhub answers HTTP 200 with all zeros", "rejected, not shown as $0")
def _():
    with get_conn() as c:
        c.execute("""INSERT INTO raw.api_responses (provider, endpoint, request_params, status_code, payload)
                     VALUES ('finnhub','quote','{"symbol":"NOPE"}',200,'{"c":0,"t":0}')""")
        process_pending(c, "finnhub")
        err = c.execute("SELECT process_error FROM raw.api_responses WHERE request_params->>'symbol'='NOPE'").fetchone()
        shown = c.execute("SELECT 1 FROM clean.stock_quotes WHERE symbol='NOPE'").fetchone()
        c.commit()
    return f"process_error='{err['process_error']}', in clean table={shown is not None}", shown is None, ""


@case(9, "API key appears in stored raw data or request params", "never stored")
def _():
    with get_conn() as c:
        hits = c.execute("SELECT count(*) n FROM raw.api_responses WHERE request_params::text LIKE '%%token%%' "
                         "OR request_params::text LIKE '%%apikey%%'").fetchone()["n"]
    return f"{hits} rows contain a key parameter", hits == 0, ""


@case(10, "Signed-in Google user whose email was never invited", "refused (not found in users)")
def _():
    with get_conn() as c:
        u = repo.find_user_by_email(c, "Stranger@Gmail.com")
    return f"lookup result={u}", u is None, ""


@case(11, "Non-admin opens /admin", "403")
def _():
    r = client_as(MEMBER).get("/admin")
    return str(r.status_code), r.status_code == 403, ""

# ---------------- cases where the system is known to be weak --------------------------------

@case(12, "Manager adds a ticker that doesn't exist (ZZZZQ)", "user told it's invalid", kind="weak")
def _():
    r = client_as(MANAGER).post(f"/teams/{EQUITIES}/watchlist", data={"kind": "stock", "symbol": "ZZZZQ"})
    with get_conn() as c:
        added = c.execute("SELECT 1 FROM watchlist_items WHERE symbol='ZZZZQ'").fetchone() is not None
    return (f"accepted={added}; card shows 'No data yet' forever", not added,
            "Validation only checks the format. Fix: look the symbol up at Finnhub before saving.")


@case(13, "Every provider call fails in a scheduled run", "job reports failure (non-zero exit)", kind="weak")
def _():
    def boom(r):
        raise httpx.ConnectError("refused")
    fake = mock(boom)                          # build it BEFORE patching httpx.Client
    original = run_pipeline.httpx.Client
    run_pipeline.httpx.Client = lambda: fake
    try:
        code = run_pipeline.main(["collect", "finnhub"])
    finally:
        run_pipeline.httpx.Client = original
    return (f"exit code {code}", code != 0,
            "Fetch failures are stored as data, so the job 'succeeds'. Cloud Scheduler shows green; "
            "only the admin page reveals it. Fix: exit 1 if all calls in a run failed, plus a log-based alert.")


@case(14, "One symbol has many fresh articles, others older ones", "news balanced across symbols", kind="weak")
def _():
    now = datetime.now(timezone.utc)
    with get_conn() as c:
        for i in range(15):
            c.execute("INSERT INTO clean.news_articles (symbol,title,url,published_at) VALUES "
                      "('AAPL',%s,%s,%s)", (f"Apple {i}", f"https://n.example/a{i}", now - timedelta(hours=i)))
        c.execute("INSERT INTO clean.news_articles (symbol,title,url,published_at) VALUES "
                  "('MSFT','Microsoft news','https://n.example/m1',%s)", (now - timedelta(days=1),))
        c.commit()
        news = repo.team_news(c, EQUITIES)
    syms = {n["symbol"] for n in news}
    return (f"symbols shown: {sorted(syms)}", "MSFT" in syms,
            "Newest-15 overall, so one busy ticker crowds out the rest (seen live: only AAPL). "
            "Fix: top 3 per symbol with a window function.")


@case(15, "Searching news by ticker (INFY, MSFT)", "relevant articles", kind="weak")
def _():
    return ("observed live: tickers match fewer and less relevant articles than company names", False,
            "GNews is keyword search. Fix: store a company name per symbol and search by it.")


@case(16, "Anyone who learns the demo access code", "cannot gain admin", kind="weak")
def _():
    r = TestClient(app, follow_redirects=False).post("/demo-login", data={"user_id": 1, "access_code": "eval-code"})
    return (f"signed in as demo Admin: {r.status_code == 303}", r.status_code != 303,
            "By design for assessors, but it's a shared secret. Fix: switch off after assessment "
            "(ENABLE_DEMO_LOGIN=false), or make demo admin read-only.")

# ---------------- write the report ------------------------------------------------------------

lines = ["# Evaluation cases", "",
         f"Generated by `scripts/run_evaluation.py` on {datetime.now(timezone.utc):%Y-%m-%d %H:%M UTC} "
         "against a fresh test database. Re-run it to reproduce.", "",
         "| # | Scenario | Expected | Actual | Result | Why / fix |",
         "|---|---|---|---|---|---|"]
for n, scenario, expected, actual, ok, kind, why in results:
    verdict = "PASS" if ok else ("WEAK (known)" if kind == "weak" else "FAIL")
    actual = actual.replace("|", "\\|")
    lines.append(f"| {n} | {scenario} | {expected} | {actual} | **{verdict}** | {why} |")
passed = sum(1 for r in results if r[4])
weak = sum(1 for r in results if not r[4] and r[5] == "weak")
lines += ["", f"**{passed} pass, {weak} known weaknesses, "
          f"{len(results) - passed - weak} unexpected failures** out of {len(results)} cases."]
out = ROOT / "docs" / "evaluation.md"
out.write_text("\n".join(lines) + "\n")
print("\n".join(lines))
