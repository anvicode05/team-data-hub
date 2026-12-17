"""Bits shared by all routes: templates, the signed-in user, and friendly errors."""
from pathlib import Path

from fastapi import HTTPException, Request
from fastapi.templating import Jinja2Templates

from app import repo
from app.db import get_pool
from app.permissions import Principal

templates = Jinja2Templates(directory=str(Path(__file__).parent / "templates"))


class NotSignedIn(Exception):
    """Raised when a page needs a user; main.py turns it into a redirect to /login."""


def render(request: Request, template: str, status_code: int = 200, **context):
    context.setdefault("user", getattr(request.state, "principal", None))
    context["status_code"] = status_code
    # Jinja2 auto-escapes {{ values }}, so text from APIs or users can't inject HTML/JS.
    return templates.TemplateResponse(request, template, context, status_code=status_code)


def current_user(request: Request) -> Principal:
    """FastAPI dependency: the signed-in user, re-read from the DB on every request."""
    user_id = request.session.get("user_id")
    if not user_id:
        raise NotSignedIn()
    with get_pool().connection() as conn:
        p = repo.load_principal(conn, user_id)
    if not p:  # user was deleted while signed in
        request.session.clear()
        raise NotSignedIn()
    request.state.principal = p
    return p


def forbid(message: str = "You don't have permission to do that.") -> HTTPException:
    return HTTPException(status_code=403, detail=message)
