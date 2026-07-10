"""Web auth: password from WEB_PASSWORD, signed cookie session."""

from __future__ import annotations

import os
import secrets
from typing import Annotated

from fastapi import Depends, Form, HTTPException, Request, status
from fastapi.responses import RedirectResponse

SESSION_KEY = "pcb_auth"
SESSION_SECRET_ENV = "WEB_SESSION_SECRET"


def web_password() -> str:
    return (os.getenv("WEB_PASSWORD") or "").strip()


def session_secret() -> str:
    secret = (os.getenv(SESSION_SECRET_ENV) or "").strip()
    if secret:
        return secret
    # stable fallback derived from password so sessions survive restarts
    # in production set WEB_SESSION_SECRET explicitly
    pw = web_password() or "dev"
    return secrets.token_hex(16) if not pw else f"pcb-{pw}-session"


def is_authenticated(request: Request) -> bool:
    return bool(request.session.get(SESSION_KEY))


def require_user(request: Request) -> None:
    if not web_password():
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="WEB_PASSWORD is not set in the environment",
        )
    if not is_authenticated(request):
        raise HTTPException(
            status_code=status.HTTP_303_SEE_OTHER,
            headers={"Location": "/login"},
        )


RequireUser = Annotated[None, Depends(require_user)]


def try_login(password: str) -> bool:
    expected = web_password()
    if not expected:
        return False
    return secrets.compare_digest(password, expected)


def login_form(
    request: Request,
    password: Annotated[str, Form()] = "",
):
    if try_login(password):
        request.session[SESSION_KEY] = True
        return RedirectResponse("/", status_code=303)
    return None


def logout(request: Request) -> RedirectResponse:
    request.session.clear()
    return RedirectResponse("/login", status_code=303)
