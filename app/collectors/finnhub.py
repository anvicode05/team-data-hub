"""Provider 1: Finnhub, latest stock quote per symbol.

Docs: https://finnhub.io/docs/api/quote  (free tier: 60 calls/minute)
Response: {"c": current, "d": change, "dp": change %, "h": high, "l": low,
           "o": open, "pc": previous close, "t": unix timestamp}
"""
import os

import httpx

from app.collectors.base import fetch_and_store, watchlist_symbols

URL = "https://finnhub.io/api/v1/quote"


def collect(conn, client: httpx.Client) -> list[int]:
    key = os.environ.get("FINNHUB_API_KEY")
    if not key:
        raise RuntimeError("FINNHUB_API_KEY is not set")
    return [
        fetch_and_store(conn, client, "finnhub", "quote", URL,
                        params={"symbol": symbol}, secret_params={"token": key})
        for symbol in watchlist_symbols(conn, "stock")
    ]
