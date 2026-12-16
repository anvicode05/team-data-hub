"""Provider 2: Frankfurter, daily exchange rates (European Central Bank data, no key needed).

Docs: https://frankfurter.dev
Response: {"amount": 1.0, "base": "USD", "date": "2026-12-16", "rates": {"INR": 85.02}}
"""
import os
from collections import defaultdict

import httpx

from app.collectors.base import fetch_and_store, watchlist_symbols

URL = os.environ.get("FRANKFURTER_URL", "https://api.frankfurter.dev/v1/latest")


def collect(conn, client: httpx.Client) -> list[int]:
    # Group pairs by base currency: USD/INR + USD/EUR -> one call with base=USD&symbols=EUR,INR
    by_base: dict[str, set[str]] = defaultdict(set)
    for pair in watchlist_symbols(conn, "fx"):
        base, quote = pair.split("/")
        by_base[base].add(quote)

    return [
        fetch_and_store(conn, client, "frankfurter", "latest", URL,
                        params={"base": base, "symbols": ",".join(sorted(quotes))})
        for base, quotes in sorted(by_base.items())
    ]
