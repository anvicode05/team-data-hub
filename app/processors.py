"""Processing stage: raw.api_responses -> clean.* tables.

Two layers, on purpose:
  parse_*()        pure functions: payload in, list of rows out. No database. Easy to unit-test.
  process_pending() reads unprocessed raw rows, calls the right parser, writes clean rows,
                   and marks each raw row processed (or records why it failed).
"""
import logging
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation

log = logging.getLogger("processor")


class ParseError(ValueError):
    """The payload doesn't look the way we expect. Recorded, never crashes the run."""


# ---------- pure parsers -------------------------------------------------------------------

def parse_finnhub(payload: dict, params: dict) -> list[dict]:
    try:
        price, ts = Decimal(str(payload["c"])), int(payload["t"])
    except (KeyError, TypeError, ValueError, InvalidOperation) as exc:
        raise ParseError(f"missing/invalid field: {exc}") from exc
    if price == 0 and ts == 0:
        # Finnhub answers an unknown symbol with HTTP 200 and all zeros instead of an error.
        raise ParseError(f"no data for symbol {params.get('symbol')!r}")
    if price < 0:
        raise ParseError(f"negative price {price}")
    dp = payload.get("dp")
    return [{
        "symbol": params["symbol"],
        "as_of": datetime.fromtimestamp(ts, tz=timezone.utc),
        "price": price,
        "change_pct": Decimal(str(dp)) if dp is not None else None,
    }]


def parse_frankfurter(payload: dict, params: dict) -> list[dict]:
    try:
        base = payload["base"]
        rate_date = datetime.strptime(payload["date"], "%Y-%m-%d").date()
        rates = payload["rates"]
    except (KeyError, TypeError, ValueError) as exc:
        raise ParseError(f"missing/invalid field: {exc}") from exc
    rows = []
    for quote, rate in rates.items():
        rate = Decimal(str(rate))
        if rate <= 0:
            raise ParseError(f"non-positive rate {base}/{quote}={rate}")
        rows.append({"base": base, "quote": quote, "rate_date": rate_date, "rate": rate})
    return rows


def parse_gnews(payload: dict, params: dict) -> list[dict]:
    articles = payload.get("articles")
    if not isinstance(articles, list):
        raise ParseError("no 'articles' list in payload")
    rows = []
    for a in articles:
        title, url = (a.get("title") or "").strip(), (a.get("url") or "").strip()
        if not title or not url.startswith(("http://", "https://")):
            continue  # skip junk articles rather than failing the whole response
        published = a.get("publishedAt")
        try:
            published_at = datetime.fromisoformat(published.replace("Z", "+00:00")) if published else None
        except ValueError:
            published_at = None
        rows.append({
            "symbol": params["q"],
            "title": title[:500],
            "url": url,
            "source_name": (a.get("source") or {}).get("name"),
            "published_at": published_at,
        })
    return rows


# ---------- database side -------------------------------------------------------------------

INSERTS = {
    "finnhub": (parse_finnhub, """
        INSERT INTO clean.stock_quotes (symbol, as_of, price, change_pct, raw_id)
        VALUES (%(symbol)s, %(as_of)s, %(price)s, %(change_pct)s, %(raw_id)s)
        ON CONFLICT (symbol, as_of) DO NOTHING"""),
    "frankfurter": (parse_frankfurter, """
        INSERT INTO clean.fx_rates (base, quote, rate_date, rate, raw_id)
        VALUES (%(base)s, %(quote)s, %(rate_date)s, %(rate)s, %(raw_id)s)
        ON CONFLICT (base, quote, rate_date) DO UPDATE
            SET rate = EXCLUDED.rate, raw_id = EXCLUDED.raw_id"""),
    "gnews": (parse_gnews, """
        INSERT INTO clean.news_articles (symbol, title, url, source_name, published_at, raw_id)
        VALUES (%(symbol)s, %(title)s, %(url)s, %(source_name)s, %(published_at)s, %(raw_id)s)
        ON CONFLICT (symbol, url) DO NOTHING"""),
}


def process_pending(conn, provider: str) -> dict:
    """Process every unprocessed raw row for one provider. Returns counts for logging/tests."""
    parse, insert_sql = INSERTS[provider]
    counts = {"processed": 0, "failed": 0, "rows_written": 0}

    pending = conn.execute(
        """SELECT id, request_params, status_code, payload FROM raw.api_responses
           WHERE provider = %s AND processed_at IS NULL ORDER BY fetched_at""",
        (provider,),
    ).fetchall()

    for raw in pending:
        error = None
        try:
            # Savepoint: if this row fails half-way, only this row's inserts are undone.
            with conn.transaction():
                if raw["status_code"] != 200 or raw["payload"] is None:
                    raise ParseError(f"fetch was not successful (status {raw['status_code']})")
                rows = parse(raw["payload"], raw["request_params"])
                for r in rows:
                    cur = conn.execute(insert_sql, {**r, "raw_id": raw["id"]})
                    counts["rows_written"] += cur.rowcount
        except ParseError as exc:
            error = str(exc)

        conn.execute(
            "UPDATE raw.api_responses SET processed_at = now(), process_error = %s WHERE id = %s",
            (error, raw["id"]),
        )
        if error:
            counts["failed"] += 1
            log.warning("raw row rejected", extra={"fields": {
                "provider": provider, "raw_id": raw["id"], "error": error}})
        else:
            counts["processed"] += 1

    log.info("processing done", extra={"fields": {"provider": provider, **counts}})
    return counts
