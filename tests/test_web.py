"""End-to-end web tests: real HTTP requests to the app, real test database.

Signs in through the demo login (Google can't be automated in tests) and checks that every
role sees and can do exactly what the permission matrix says, through the actual URLs.
"""
import os

import pytest

os.environ.update({
    "SESSION_SECRET": "x" * 40,
    "COOKIE_SECURE": "false",          # TestClient talks plain http
    "ENABLE_DEMO_LOGIN": "true",
    "DEMO_ACCESS_CODE": "test-code",
})

from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402

# Seed ids: 1 admin, 2 Acme manager (Equities + FX Desk), 3 Acme member (Equities),
#           6 Globex member (Tech Research). Teams: 1 Equities, 2 FX Desk, 3 Tech Research.
ADMIN, MANAGER, MEMBER, GLOBEX_MEMBER = 1, 2, 3, 6
EQUITIES, FX_DESK, TECH = 1, 2, 3


def client_as(user_id: int | None) -> TestClient:
    c = TestClient(app, follow_redirects=False)
    if user_id is not None:
        r = c.post("/demo-login", data={"user_id": user_id, "access_code": "test-code"})
        assert r.status_code == 303, r.text
    return c


# ---------- sign-in ----------------------------------------------------------------------

def test_signed_out_user_is_sent_to_login():
    r = client_as(None).get("/teams/1")
    assert r.status_code == 303 and r.headers["location"] == "/login"


def test_wrong_demo_code_is_refused():
    r = TestClient(app).post("/demo-login", data={"user_id": MEMBER, "access_code": "guess"})
    assert r.status_code == 403


def test_demo_login_cannot_impersonate_a_real_user(conn):
    real_id = conn.execute(
        "INSERT INTO users (email, org_id) VALUES ('real.person@gmail.com', 1) RETURNING id"
    ).fetchone()["id"]
    conn.commit()
    try:
        r = TestClient(app).post("/demo-login", data={"user_id": real_id, "access_code": "test-code"})
        assert r.status_code == 403
    finally:
        conn.execute("DELETE FROM users WHERE id = %s", (real_id,))
        conn.commit()


def test_health_endpoint():
    assert client_as(None).get("/health").json() == {"status": "ok"}


# ---------- data separation (viewing) --------------------------------------------------

def test_member_sees_own_team_data():
    r = client_as(MEMBER).get(f"/teams/{EQUITIES}")
    assert r.status_code == 200 and "AAPL" in r.text and "INFY" in r.text


def test_member_cannot_open_another_orgs_team():
    r = client_as(MEMBER).get(f"/teams/{TECH}")
    assert r.status_code == 403 and "NVDA" not in r.text


def test_globex_member_cannot_open_acme_team():
    r = client_as(GLOBEX_MEMBER).get(f"/teams/{EQUITIES}")
    assert r.status_code == 403 and "INFY" not in r.text


def test_home_lists_only_own_teams():
    r = client_as(MANAGER).get("/")
    assert "Equities" in r.text and "FX Desk" in r.text and "Tech Research" not in r.text


def test_admin_sees_every_team():
    r = client_as(ADMIN).get(f"/teams/{TECH}")
    assert r.status_code == 200 and "NVDA" in r.text


def test_unknown_team_is_404():
    assert client_as(ADMIN).get("/teams/99999").status_code == 404


# ---------- role separation (changing things) -------------------------------------------

def test_member_cannot_change_watchlist():
    r = client_as(MEMBER).post(f"/teams/{EQUITIES}/watchlist", data={"kind": "stock", "symbol": "TSLA"})
    assert r.status_code == 403


def test_manager_can_add_and_remove_symbol(conn):
    c = client_as(MANAGER)
    c.post(f"/teams/{EQUITIES}/watchlist", data={"kind": "stock", "symbol": " tsla "})
    item = conn.execute(
        "SELECT id FROM watchlist_items WHERE team_id = %s AND symbol = 'TSLA'", (EQUITIES,)).fetchone()
    assert item, "symbol should be stored upper-cased and trimmed"
    c.post(f"/teams/{EQUITIES}/watchlist/{item['id']}/delete")
    gone = conn.execute("SELECT 1 FROM watchlist_items WHERE id = %s", (item["id"],)).fetchone()
    assert gone is None


def test_manager_cannot_change_another_teams_watchlist():
    r = client_as(MANAGER).post(f"/teams/{TECH}/watchlist", data={"kind": "stock", "symbol": "TSLA"})
    assert r.status_code == 403


def test_manager_cannot_delete_other_teams_item_by_guessing_id(conn):
    nvda = conn.execute("SELECT id FROM watchlist_items WHERE team_id = %s AND symbol = 'NVDA'",
                        (TECH,)).fetchone()["id"]
    # Manager uses HIS team's URL but Globex's item id
    client_as(MANAGER).post(f"/teams/{EQUITIES}/watchlist/{nvda}/delete")
    assert conn.execute("SELECT 1 FROM watchlist_items WHERE id = %s", (nvda,)).fetchone()


def test_invalid_symbol_is_rejected(conn):
    c = client_as(MANAGER)
    c.post(f"/teams/{EQUITIES}/watchlist", data={"kind": "stock", "symbol": "<script>"})
    assert conn.execute("SELECT 1 FROM watchlist_items WHERE symbol ILIKE '%%script%%'").fetchone() is None


def test_manager_cannot_make_someone_a_manager():
    r = client_as(MANAGER).post(f"/teams/{EQUITIES}/members",
                                data={"email": "new.hire@acme.example.com", "role": "manager"})
    assert r.status_code == 403


def test_manager_cannot_add_person_from_other_org():
    r = client_as(MANAGER).post(f"/teams/{EQUITIES}/members",
                                data={"email": "analyst@globex.example.com", "role": "member"})
    assert r.status_code == 403


def test_manager_invites_new_member_into_own_org(conn):
    client_as(MANAGER).post(f"/teams/{FX_DESK}/members", data={"email": "New.Hire@Acme.com"})
    u = conn.execute("SELECT id, org_id FROM users WHERE email = 'new.hire@acme.com'").fetchone()
    assert u and u["org_id"] == 1
    conn.execute("DELETE FROM users WHERE id = %s", (u["id"],))
    conn.commit()


def test_non_admins_cannot_open_admin():
    assert client_as(MANAGER).get("/admin").status_code == 403
    assert client_as(MEMBER).get("/admin").status_code == 403
    assert client_as(MEMBER).post("/admin/orgs", data={"name": "Evil Corp"}).status_code == 403


def test_admin_page_loads_with_pipeline_health():
    r = client_as(ADMIN).get("/admin")
    assert r.status_code == 200 and "Data pipeline" in r.text and "Acme Capital" in r.text


@pytest.mark.parametrize("bad_email", ["not-an-email", "a@b", "x@y.z' OR 1=1 --"])
def test_bad_emails_never_reach_the_database(bad_email, conn):
    client_as(ADMIN).post("/admin/users", data={"email": bad_email})
    assert conn.execute("SELECT 1 FROM users WHERE email = %s", (bad_email.lower(),)).fetchone() is None
