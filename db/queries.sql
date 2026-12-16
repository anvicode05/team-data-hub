-- queries.sql — the JOIN / aggregate queries the assignment asks for.
-- Practise writing these yourself: the interview has a no-AI SQL round.

-- Q1. Latest price of every stock on the watchlists of the teams a given user belongs to.
--     This is the core "segmentation" query: data is shared, visibility comes via joins.
SELECT t.name AS team, w.symbol, q.price, q.change_pct, q.as_of
FROM team_memberships tm
JOIN teams t            ON t.id = tm.team_id
JOIN watchlist_items w  ON w.team_id = t.id AND w.kind = 'stock'
JOIN LATERAL (                       -- for each symbol, pick only its newest quote
    SELECT price, change_pct, as_of
    FROM clean.stock_quotes s
    WHERE s.symbol = w.symbol
    ORDER BY as_of DESC
    LIMIT 1
) q ON true
WHERE tm.user_id = 3                 -- Meera (Member, Equities)
ORDER BY t.name, w.symbol;

-- Q2. Aggregate: per organisation, how many teams, members and tracked symbols.
SELECT o.name                         AS organisation,
       COUNT(DISTINCT t.id)           AS teams,
       COUNT(DISTINCT tm.user_id)     AS people,
       COUNT(DISTINCT w.symbol)       AS symbols_tracked
FROM organisations o
LEFT JOIN teams t             ON t.org_id = o.id
LEFT JOIN team_memberships tm ON tm.team_id = t.id
LEFT JOIN watchlist_items w   ON w.team_id = t.id
GROUP BY o.name
ORDER BY o.name;

-- Q3. Ingestion health (for the admin page): calls and failures per provider, last 24h.
SELECT provider,
       COUNT(*)                                      AS calls,
       COUNT(*) FILTER (WHERE status_code >= 400)    AS failures,
       MAX(fetched_at)                               AS last_fetch
FROM raw.api_responses
WHERE fetched_at > now() - interval '24 hours'
GROUP BY provider;
