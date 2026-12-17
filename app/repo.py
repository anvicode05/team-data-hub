"""All SQL the web app runs, in one place. Routes call these functions and never write SQL.

Every query that returns team data takes a team_id that the caller has ALREADY checked with
app.permissions. Data access is segmented by: user -> team_memberships -> team -> watchlist.
"""
from app.permissions import Principal, Team


# ---------- identity ---------------------------------------------------------------------

def load_principal(conn, user_id: int) -> Principal | None:
    u = conn.execute(
        "SELECT id, email, full_name, org_id, is_admin FROM users WHERE id = %s", (user_id,)
    ).fetchone()
    if not u:
        return None
    roles = conn.execute(
        "SELECT team_id, role FROM team_memberships WHERE user_id = %s", (user_id,)
    ).fetchall()
    return Principal(**u, team_roles={r["team_id"]: r["role"] for r in roles})


def find_user_by_email(conn, email: str) -> dict | None:
    return conn.execute(
        "SELECT id, email, full_name, org_id, is_admin FROM users WHERE email = %s",
        (email.strip().lower(),),
    ).fetchone()


def demo_users(conn) -> list[dict]:
    return conn.execute(
        "SELECT id, email, full_name, is_admin FROM users "
        "WHERE email LIKE '%%.example.com' ORDER BY is_admin DESC, id"
    ).fetchall()


# ---------- teams ------------------------------------------------------------------------

def get_team(conn, team_id: int) -> Team | None:
    r = conn.execute("SELECT id, org_id, name FROM teams WHERE id = %s", (team_id,)).fetchone()
    return Team(**r) if r else None


def teams_for(conn, p: Principal) -> list[dict]:
    """Admins see every team; everyone else sees only teams they belong to."""
    return conn.execute(
        """SELECT t.id, t.name, o.name AS org_name, tm.role,
                  (SELECT count(*) FROM team_memberships x WHERE x.team_id = t.id) AS people,
                  (SELECT count(*) FROM watchlist_items w WHERE w.team_id = t.id) AS symbols
           FROM teams t
           JOIN organisations o ON o.id = t.org_id
           LEFT JOIN team_memberships tm ON tm.team_id = t.id AND tm.user_id = %(uid)s
           WHERE %(admin)s OR tm.user_id IS NOT NULL
           ORDER BY o.name, t.name""",
        {"uid": p.id, "admin": p.is_admin},
    ).fetchall()


def team_members(conn, team_id: int) -> list[dict]:
    return conn.execute(
        """SELECT u.id, u.email, u.full_name, tm.role
           FROM team_memberships tm JOIN users u ON u.id = tm.user_id
           WHERE tm.team_id = %s ORDER BY tm.role, u.email""",
        (team_id,),
    ).fetchall()


# ---------- team dashboard data ----------------------------------------------------------

def team_stocks(conn, team_id: int) -> list[dict]:
    """Each stock on the team's watchlist with its newest quote (NULLs if none fetched yet)."""
    return conn.execute(
        """SELECT w.id AS item_id, w.symbol, q.price, q.change_pct, q.as_of
           FROM watchlist_items w
           LEFT JOIN LATERAL (
               SELECT price, change_pct, as_of FROM clean.stock_quotes s
               WHERE s.symbol = w.symbol ORDER BY as_of DESC LIMIT 1
           ) q ON true
           WHERE w.team_id = %s AND w.kind = 'stock'
           ORDER BY w.symbol""",
        (team_id,),
    ).fetchall()


def team_price_history(conn, team_id: int, points: int = 48) -> dict[str, list[dict]]:
    """Last N quotes per watchlist symbol, oldest first, for the charts."""
    rows = conn.execute(
        """SELECT symbol, as_of, price FROM (
               SELECT s.symbol, s.as_of, s.price,
                      row_number() OVER (PARTITION BY s.symbol ORDER BY s.as_of DESC) AS rn
               FROM clean.stock_quotes s
               WHERE s.symbol IN (SELECT symbol FROM watchlist_items
                                  WHERE team_id = %s AND kind = 'stock')
           ) ranked
           WHERE rn <= %s
           ORDER BY symbol, as_of""",
        (team_id, points),
    ).fetchall()
    history: dict[str, list[dict]] = {}
    for r in rows:
        history.setdefault(r["symbol"], []).append(
            {"t": r["as_of"].isoformat(), "price": float(r["price"])})
    return history


def team_fx(conn, team_id: int) -> list[dict]:
    """Each FX pair with its latest rate and the change vs the previous available day."""
    return conn.execute(
        """SELECT w.id AS item_id, w.symbol, cur.rate, cur.rate_date,
                  CASE WHEN prev.rate IS NOT NULL
                       THEN round((cur.rate - prev.rate) / prev.rate * 100, 3) END AS change_pct
           FROM watchlist_items w
           LEFT JOIN LATERAL (
               SELECT rate, rate_date FROM clean.fx_rates f
               WHERE f.base = split_part(w.symbol, '/', 1) AND f.quote = split_part(w.symbol, '/', 2)
               ORDER BY rate_date DESC LIMIT 1
           ) cur ON true
           LEFT JOIN LATERAL (
               SELECT rate FROM clean.fx_rates f
               WHERE f.base = split_part(w.symbol, '/', 1) AND f.quote = split_part(w.symbol, '/', 2)
                 AND f.rate_date < cur.rate_date
               ORDER BY rate_date DESC LIMIT 1
           ) prev ON true
           WHERE w.team_id = %s AND w.kind = 'fx'
           ORDER BY w.symbol""",
        (team_id,),
    ).fetchall()


def team_news(conn, team_id: int, limit: int = 15) -> list[dict]:
    return conn.execute(
        """SELECT n.symbol, n.title, n.url, n.source_name, n.published_at
           FROM clean.news_articles n
           WHERE n.symbol IN (SELECT symbol FROM watchlist_items
                              WHERE team_id = %s AND kind = 'stock')
           ORDER BY n.published_at DESC NULLS LAST
           LIMIT %s""",
        (team_id, limit),
    ).fetchall()


# ---------- team management (callers must check can_manage_team first) --------------------

def add_watchlist_item(conn, team_id: int, kind: str, symbol: str, added_by: int) -> bool:
    cur = conn.execute(
        """INSERT INTO watchlist_items (team_id, kind, symbol, added_by) VALUES (%s, %s, %s, %s)
           ON CONFLICT (team_id, kind, symbol) DO NOTHING""",
        (team_id, kind, symbol, added_by),
    )
    return cur.rowcount == 1


def remove_watchlist_item(conn, team_id: int, item_id: int) -> bool:
    # team_id in the WHERE clause: you can't delete another team's item by guessing its id
    cur = conn.execute("DELETE FROM watchlist_items WHERE id = %s AND team_id = %s", (item_id, team_id))
    return cur.rowcount == 1


def create_user(conn, email: str, full_name: str | None, org_id: int | None,
                is_admin: bool = False) -> int:
    return conn.execute(
        """INSERT INTO users (email, full_name, org_id, is_admin) VALUES (%s, %s, %s, %s)
           RETURNING id""",
        (email.strip().lower(), full_name, org_id, is_admin),
    ).fetchone()["id"]


def set_membership(conn, team_id: int, user_id: int, role: str) -> None:
    conn.execute(
        """INSERT INTO team_memberships (team_id, user_id, role) VALUES (%s, %s, %s)
           ON CONFLICT (team_id, user_id) DO UPDATE SET role = EXCLUDED.role""",
        (team_id, user_id, role),
    )


def remove_membership(conn, team_id: int, user_id: int) -> bool:
    cur = conn.execute(
        "DELETE FROM team_memberships WHERE team_id = %s AND user_id = %s", (team_id, user_id))
    return cur.rowcount == 1


# ---------- admin ------------------------------------------------------------------------

def organisations(conn) -> list[dict]:
    return conn.execute(
        """SELECT o.id, o.name,
                  COUNT(DISTINCT t.id)       AS teams,
                  COUNT(DISTINCT tm.user_id) AS people,
                  COUNT(DISTINCT w.symbol)   AS symbols
           FROM organisations o
           LEFT JOIN teams t             ON t.org_id = o.id
           LEFT JOIN team_memberships tm ON tm.team_id = t.id
           LEFT JOIN watchlist_items w   ON w.team_id = t.id
           GROUP BY o.id, o.name ORDER BY o.name"""
    ).fetchall()


def all_users(conn) -> list[dict]:
    return conn.execute(
        """SELECT u.id, u.email, u.full_name, u.is_admin, o.name AS org_name,
                  string_agg(t.name || ' (' || tm.role || ')', ', ' ORDER BY t.name) AS teams
           FROM users u
           LEFT JOIN organisations o     ON o.id = u.org_id
           LEFT JOIN team_memberships tm ON tm.user_id = u.id
           LEFT JOIN teams t             ON t.id = tm.team_id
           GROUP BY u.id, o.name ORDER BY u.is_admin DESC, o.name NULLS FIRST, u.email"""
    ).fetchall()


def create_org(conn, name: str) -> int:
    return conn.execute(
        "INSERT INTO organisations (name) VALUES (%s) RETURNING id", (name,)).fetchone()["id"]


def create_team(conn, org_id: int, name: str) -> int:
    return conn.execute(
        "INSERT INTO teams (org_id, name) VALUES (%s, %s) RETURNING id", (org_id, name)
    ).fetchone()["id"]


def ingestion_health(conn) -> list[dict]:
    return conn.execute(
        """SELECT provider,
                  COUNT(*)                                          AS calls,
                  COUNT(*) FILTER (WHERE status_code <> 200)        AS fetch_failures,
                  COUNT(*) FILTER (WHERE process_error IS NOT NULL) AS rejected,
                  COUNT(*) FILTER (WHERE processed_at IS NULL)      AS pending,
                  MAX(fetched_at)                                   AS last_fetch
           FROM raw.api_responses
           WHERE fetched_at > now() - interval '24 hours'
           GROUP BY provider ORDER BY provider"""
    ).fetchall()


def recent_errors(conn, limit: int = 10) -> list[dict]:
    return conn.execute(
        """SELECT id, provider, request_params, status_code,
                  COALESCE(process_error, error) AS error, fetched_at
           FROM raw.api_responses
           WHERE error IS NOT NULL OR process_error IS NOT NULL
           ORDER BY fetched_at DESC LIMIT %s""",
        (limit,),
    ).fetchall()
