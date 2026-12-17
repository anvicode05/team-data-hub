"""Sign-in: Google (OpenID Connect) for real users, plus an optional demo login for assessors.

Flow for Google:
  /login          -> redirect the browser to Google
  Google          -> user signs in there; we never see their password
  /auth/callback  -> Google redirects back with a one-time code; Authlib swaps it for the
                     user's verified email; we look that email up in our users table.

Access is invite-only: a valid Google account is not enough, the email must already exist
in `users` (an Admin or Manager added it). Otherwise anyone with Gmail could get in.

The session cookie stores only the user id, signed with SESSION_SECRET so it can't be forged.
"""
import logging
import os
import secrets

from authlib.integrations.starlette_client import OAuth, OAuthError
from fastapi import APIRouter, Form, Request
from fastapi.responses import RedirectResponse

from app import repo
from app.db import get_pool
from app.web_common import render

log = logging.getLogger("auth")
router = APIRouter()

oauth = OAuth()
GOOGLE_ENABLED = bool(os.environ.get("GOOGLE_CLIENT_ID") and os.environ.get("GOOGLE_CLIENT_SECRET"))
if GOOGLE_ENABLED:
    oauth.register(
        name="google",
        server_metadata_url="https://accounts.google.com/.well-known/openid-configuration",
        client_id=os.environ["GOOGLE_CLIENT_ID"],
        client_secret=os.environ["GOOGLE_CLIENT_SECRET"],
        client_kwargs={"scope": "openid email profile"},
    )


def demo_enabled() -> bool:
    return os.environ.get("ENABLE_DEMO_LOGIN") == "true" and bool(os.environ.get("DEMO_ACCESS_CODE"))


def start_session(request: Request, user_id: int, method: str) -> None:
    request.session.clear()  # new session on login: prevents session fixation
    request.session["user_id"] = user_id
    log.info("login", extra={"fields": {"user_id": user_id, "method": method}})


@router.get("/login")
def login_page(request: Request):
    return render(request, "login.html", google_enabled=GOOGLE_ENABLED, demo_enabled=demo_enabled())


@router.get("/login/google")
async def login_google(request: Request):
    if not GOOGLE_ENABLED:
        return render(request, "error.html", status_code=503,
                      message="Google sign-in is not configured on this server.")
    # In the cloud the app sits behind a proxy, so set the exact public URL explicitly.
    redirect_uri = os.environ.get("OAUTH_REDIRECT_URI") or str(request.url_for("auth_callback"))
    return await oauth.google.authorize_redirect(request, redirect_uri)


@router.get("/auth/callback", name="auth_callback")
async def auth_callback(request: Request):
    try:
        token = await oauth.google.authorize_access_token(request)
    except OAuthError as exc:
        log.warning("google sign-in failed", extra={"fields": {"error": exc.error}})
        return render(request, "error.html", status_code=400, message="Google sign-in failed. Please try again.")

    info = token.get("userinfo") or {}
    if not info.get("email_verified"):
        return render(request, "error.html", status_code=403, message="Your Google email is not verified.")

    with get_pool().connection() as conn:
        user = repo.find_user_by_email(conn, info["email"])
        if user and not user["full_name"] and info.get("name"):
            conn.execute("UPDATE users SET full_name = %s WHERE id = %s", (info["name"][:120], user["id"]))

    if not user:
        log.warning("login refused: not invited", extra={"fields": {"email_domain": info["email"].split("@")[-1]}})
        return render(request, "error.html", status_code=403,
                      message=f"{info['email']} has not been invited. Ask your team manager or an admin to add you.")

    start_session(request, user["id"], "google")
    return RedirectResponse("/", status_code=303)


@router.get("/demo-login")
def demo_login_page(request: Request):
    if not demo_enabled():
        return render(request, "error.html", status_code=404, message="Not found.")
    with get_pool().connection() as conn:
        users = repo.demo_users(conn)
    return render(request, "demo_login.html", users=users)


@router.post("/demo-login")
def demo_login(request: Request, user_id: int = Form(...), access_code: str = Form(...)):
    if not demo_enabled():
        return render(request, "error.html", status_code=404, message="Not found.")
    # compare_digest takes the same time whatever the input, so timing can't leak the code
    if not secrets.compare_digest(access_code, os.environ["DEMO_ACCESS_CODE"]):
        log.warning("demo login: wrong access code")
        return render(request, "error.html", status_code=403, message="Wrong access code.")
    with get_pool().connection() as conn:
        allowed = {u["id"] for u in repo.demo_users(conn)}
    if user_id not in allowed:  # only the *.example.com demo accounts, never real users
        return render(request, "error.html", status_code=403, message="Not a demo account.")
    start_session(request, user_id, "demo")
    return RedirectResponse("/", status_code=303)


@router.get("/logout")
def logout(request: Request):
    request.session.clear()
    return RedirectResponse("/login", status_code=303)
