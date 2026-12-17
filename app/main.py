"""The web application. Run locally with:  uvicorn app.main:app --reload

Every route that shows or changes team data follows the same three steps:
  1. who are you?           -> Depends(current_user)          (else redirect to /login)
  2. may you do this?       -> app.permissions.can_*()        (else 403 page)
  3. do it                  -> app.repo.*()                   (parameterised SQL)
"""
import logging
import os
import time
from pathlib import Path

import psycopg
from fastapi import Depends, FastAPI, Form, HTTPException, Request
from fastapi.responses import JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.sessions import SessionMiddleware

from app import auth, repo
from app.db import get_pool
from app.logging_config import setup_logging
from app.permissions import (Principal, can_add_member, can_administer, can_assign_role,
                             can_manage_team, can_view_team)
from app.validation import (ValidationError, clean_email, clean_name, clean_role, clean_symbol)
from app.web_common import NotSignedIn, current_user, forbid, render

setup_logging(os.environ.get("LOG_LEVEL", "INFO"))
log = logging.getLogger("web")

SESSION_SECRET = os.environ.get("SESSION_SECRET")
if not SESSION_SECRET or len(SESSION_SECRET) < 32:
    raise RuntimeError("SESSION_SECRET must be set to a random string of 32+ characters")

app = FastAPI(title="Team Data Hub", docs_url=None, redoc_url=None)
app.add_middleware(
    SessionMiddleware,
    secret_key=SESSION_SECRET,
    same_site="lax",                                   # cookie not sent on cross-site POSTs (CSRF)
    https_only=os.environ.get("COOKIE_SECURE", "true") == "true",
    max_age=8 * 60 * 60,                               # sign in again after 8 hours
)
app.include_router(auth.router)
# CSS and Chart.js are bundled in app/static (Pico 2.1.1, Chart.js 4.6.3) instead of loaded
# from a CDN: no third-party dependency at runtime, and nothing can be swapped under us.
app.mount("/static", StaticFiles(directory=str(Path(__file__).parent / "static")), name="static")


# ---------- cross-cutting: request logging and error pages --------------------------------

@app.middleware("http")
async def log_requests(request: Request, call_next):
    start = time.perf_counter()
    response = await call_next(request)
    if request.url.path != "/health":
        log.info("request", extra={"fields": {
            "method": request.method, "path": request.url.path, "status": response.status_code,
            "ms": round((time.perf_counter() - start) * 1000, 1),
            "user_id": request.session.get("user_id"),
        }})
    return response


@app.exception_handler(NotSignedIn)
async def not_signed_in(request: Request, exc: NotSignedIn):
    return RedirectResponse("/login", status_code=303)


@app.exception_handler(HTTPException)
async def http_error(request: Request, exc: HTTPException):
    if exc.status_code == 403:
        log.warning("forbidden", extra={"fields": {"path": request.url.path,
                                                   "user_id": request.session.get("user_id")}})
    return render(request, "error.html", status_code=exc.status_code, message=exc.detail)


def flash(request: Request, message: str, kind: str = "ok") -> None:
    request.session["flash"] = {"message": message, "kind": kind}


def back_to(url: str) -> RedirectResponse:
    return RedirectResponse(url, status_code=303)  # 303: after a POST, the browser does a GET


def load_team_or_404(conn, team_id: int):
    team = repo.get_team(conn, team_id)
    if not team:
        raise HTTPException(404, "Team not found.")
    return team


# ---------- pages ------------------------------------------------------------------------

@app.get("/health")
def health():
    """For the cloud's health probe. Checks the database answers too."""
    with get_pool().connection() as conn:
        conn.execute("SELECT 1")
    return JSONResponse({"status": "ok"})


@app.get("/")
def home(request: Request, user: Principal = Depends(current_user)):
    with get_pool().connection() as conn:
        teams = repo.teams_for(conn, user)
    if len(teams) == 1 and not user.is_admin:
        return back_to(f"/teams/{teams[0]['id']}")  # most people have one team: skip the list
    return render(request, "home.html", teams=teams, flash=request.session.pop("flash", None))


@app.get("/teams/{team_id}")
def team_page(request: Request, team_id: int, user: Principal = Depends(current_user)):
    with get_pool().connection() as conn:
        team = load_team_or_404(conn, team_id)
        if not can_view_team(user, team):
            raise forbid("You are not a member of this team.")
        context = {
            "team": team,
            "stocks": repo.team_stocks(conn, team_id),
            "history": repo.team_price_history(conn, team_id),
            "fx": repo.team_fx(conn, team_id),
            "news": repo.team_news(conn, team_id),
            "members": repo.team_members(conn, team_id),
            "can_manage": can_manage_team(user, team),
            "my_role": "admin" if user.is_admin and team_id not in user.team_roles
                       else user.team_roles.get(team_id),
        }
    return render(request, "team.html", flash=request.session.pop("flash", None), **context)


# ---------- manager actions --------------------------------------------------------------

@app.post("/teams/{team_id}/watchlist")
def add_symbol(request: Request, team_id: int, kind: str = Form(...), symbol: str = Form(...),
               user: Principal = Depends(current_user)):
    with get_pool().connection() as conn:
        team = load_team_or_404(conn, team_id)
        if not can_manage_team(user, team):
            raise forbid("Only this team's manager can change the watchlist.")
        try:
            symbol = clean_symbol(kind, symbol)
        except ValidationError as exc:
            flash(request, str(exc), "error")
            return back_to(f"/teams/{team_id}")
        added = repo.add_watchlist_item(conn, team_id, kind, symbol, user.id)
    flash(request, f"Added {symbol}. Data appears after the next scheduled fetch." if added
          else f"{symbol} is already on the watchlist.")
    return back_to(f"/teams/{team_id}")


@app.post("/teams/{team_id}/watchlist/{item_id}/delete")
def remove_symbol(request: Request, team_id: int, item_id: int, user: Principal = Depends(current_user)):
    with get_pool().connection() as conn:
        team = load_team_or_404(conn, team_id)
        if not can_manage_team(user, team):
            raise forbid("Only this team's manager can change the watchlist.")
        removed = repo.remove_watchlist_item(conn, team_id, item_id)
    flash(request, "Removed." if removed else "Nothing to remove.")
    return back_to(f"/teams/{team_id}")


@app.post("/teams/{team_id}/members")
def add_member(request: Request, team_id: int, email: str = Form(...), role: str = Form("member"),
               user: Principal = Depends(current_user)):
    with get_pool().connection() as conn:
        team = load_team_or_404(conn, team_id)
        if not can_manage_team(user, team):
            raise forbid("Only this team's manager can add people.")
        try:
            email, role = clean_email(email), clean_role(role)
        except ValidationError as exc:
            flash(request, str(exc), "error")
            return back_to(f"/teams/{team_id}")
        if not can_assign_role(user, role):
            raise forbid("Only an admin can make someone a manager.")

        existing = repo.find_user_by_email(conn, email)
        if existing and not can_add_member(user, team, existing["org_id"]):
            raise forbid("That person belongs to a different organisation.")
        # New people join the team's organisation and can then sign in with Google.
        new_id = existing["id"] if existing else repo.create_user(conn, email, None, team.org_id)
        repo.set_membership(conn, team_id, new_id, role)
    flash(request, f"{email} added as {role}.")
    return back_to(f"/teams/{team_id}")


@app.post("/teams/{team_id}/members/{member_id}/delete")
def remove_member(request: Request, team_id: int, member_id: int, user: Principal = Depends(current_user)):
    with get_pool().connection() as conn:
        team = load_team_or_404(conn, team_id)
        if not can_manage_team(user, team):
            raise forbid("Only this team's manager can remove people.")
        target_role = next((m["role"] for m in repo.team_members(conn, team_id) if m["id"] == member_id), None)
        if target_role == "manager" and not user.is_admin:
            raise forbid("Only an admin can remove a manager.")
        repo.remove_membership(conn, team_id, member_id)
    flash(request, "Removed from team.")
    return back_to(f"/teams/{team_id}")


# ---------- admin ------------------------------------------------------------------------

def require_admin(user: Principal = Depends(current_user)) -> Principal:
    if not can_administer(user):
        raise forbid("Admins only.")
    return user


@app.get("/admin")
def admin_page(request: Request, user: Principal = Depends(require_admin)):
    with get_pool().connection() as conn:
        context = {
            "orgs": repo.organisations(conn),
            "teams": repo.teams_for(conn, user),
            "users": repo.all_users(conn),
            "health": repo.ingestion_health(conn),
            "errors": repo.recent_errors(conn),
        }
    return render(request, "admin.html", flash=request.session.pop("flash", None), **context)


def admin_action(request: Request, action):
    """Run one admin change; turn bad input or DB constraint errors into a friendly message."""
    try:
        with get_pool().connection() as conn:
            message = action(conn)
        flash(request, message)
    except ValidationError as exc:
        flash(request, str(exc), "error")
    except psycopg.errors.UniqueViolation:
        flash(request, "That already exists.", "error")
    except psycopg.errors.ForeignKeyViolation:
        flash(request, "That organisation or team doesn't exist.", "error")
    return back_to("/admin")


@app.post("/admin/orgs")
def admin_create_org(request: Request, name: str = Form(...), user: Principal = Depends(require_admin)):
    return admin_action(request, lambda c: f"Created organisation #{repo.create_org(c, clean_name(name, 'Organisation name'))}.")


@app.post("/admin/teams")
def admin_create_team(request: Request, org_id: int = Form(...), name: str = Form(...),
                      user: Principal = Depends(require_admin)):
    return admin_action(request, lambda c: f"Created team #{repo.create_team(c, org_id, clean_name(name, 'Team name'))}.")


@app.post("/admin/users")
def admin_create_user(request: Request, email: str = Form(...), full_name: str = Form(""),
                      org_id: str = Form(""), is_admin: bool = Form(False),
                      user: Principal = Depends(require_admin)):
    def action(conn):
        name = clean_name(full_name, "Full name", 120) if full_name.strip() else None
        new_id = repo.create_user(conn, clean_email(email), name, int(org_id) if org_id else None, is_admin)
        return f"Created user #{new_id}."
    return admin_action(request, action)


@app.post("/admin/memberships")
def admin_set_membership(request: Request, team_id: int = Form(...), email: str = Form(...),
                         role: str = Form(...), user: Principal = Depends(require_admin)):
    def action(conn):
        target = repo.find_user_by_email(conn, clean_email(email))
        team = repo.get_team(conn, team_id)
        if not target or not team:
            raise ValidationError("Unknown user or team.")
        if target["org_id"] not in (None, team.org_id):
            raise ValidationError("User and team are in different organisations.")
        repo.set_membership(conn, team_id, target["id"], clean_role(role))
        return f"{target['email']} is now {role} of {team.name}."
    return admin_action(request, action)
