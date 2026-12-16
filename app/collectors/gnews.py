"""Provider 3: GNews, recent news articles per stock symbol.

Docs: https://gnews.io/docs  (free tier: about 100 requests/day, so run this less often than prices)
Response: {"totalArticles": n, "articles": [{"title", "description", "url",
           "publishedAt", "source": {"name", "url"}, ...}]}
"""
import os

import httpx

from app.collectors.base import fetch_and_store, watchlist_symbols

URL = "https://gnews.io/api/v4/search"
MAX_ARTICLES = 5


def collect(conn, client: httpx.Client) -> list[int]:
    key = os.environ.get("GNEWS_API_KEY")
    if not key:
        raise RuntimeError("GNEWS_API_KEY is not set")
    # Known weakness: searching "MSFT" finds fewer articles than "Microsoft". See the evaluation cases.
    return [
        fetch_and_store(conn, client, "gnews", "search", URL,
                        params={"q": symbol, "lang": "en", "max": MAX_ARTICLES},
                        secret_params={"apikey": key})
        for symbol in watchlist_symbols(conn, "stock")
    ]
