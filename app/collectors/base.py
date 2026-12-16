"""Shared logic for every collector: call an API, store the raw response, never crash.

A collector's only job is "fetch and store exactly what came back". No parsing here.
That keeps collection and processing independently testable (an explicit requirement).
"""
import logging

import httpx
from psycopg.types.json import Jsonb

log = logging.getLogger("collector")

TIMEOUT_SECONDS = 15


def fetch_and_store(conn, client: httpx.Client, provider: str, endpoint: str, url: str,
                    params: dict, secret_params: dict | None = None) -> int:
    """GET url, insert one row into raw.api_responses, return its id.

    params        -> sent to the API AND saved in the raw row (so we know what we asked for)
    secret_params -> sent to the API but NEVER saved or logged (API keys)
    """
    status, payload, error = 0, None, None
    try:
        resp = client.get(url, params={**params, **(secret_params or {})}, timeout=TIMEOUT_SECONDS)
        status = resp.status_code
        try:
            payload = resp.json()
        except ValueError:
            error = f"non-JSON body: {resp.text[:200]}"
        if status >= 400 and not error:
            error = f"HTTP {status}"
    except httpx.HTTPError as exc:  # DNS failure, timeout, connection refused...
        # status stays 0 = "no HTTP response at all". str(exc) has no query string, so no key leaks.
        error = f"{type(exc).__name__}: {exc}"

    row = conn.execute(
        """INSERT INTO raw.api_responses
               (provider, endpoint, request_params, status_code, payload, error)
           VALUES (%s, %s, %s, %s, %s, %s) RETURNING id""",
        (provider, endpoint, Jsonb(params), status,
         Jsonb(payload) if payload is not None else None, error),
    ).fetchone()

    fields = {"provider": provider, "endpoint": endpoint, "params": params,
              "status": status, "raw_id": row["id"]}
    if error:
        log.warning("fetch failed", extra={"fields": {**fields, "error": error}})
    else:
        log.info("fetched", extra={"fields": fields})
    return row["id"]


def watchlist_symbols(conn, kind: str) -> list[str]:
    """Every distinct symbol any team tracks. We fetch each symbol once, not once per team."""
    rows = conn.execute(
        "SELECT DISTINCT symbol FROM watchlist_items WHERE kind = %s ORDER BY symbol", (kind,)
    )
    return [r["symbol"] for r in rows]
