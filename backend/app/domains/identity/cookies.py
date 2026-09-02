"""One place that knows how the refresh cookie is shaped.

Path-scoped to /api/auth so the browser never attaches it to the other 176
endpoints, and SameSite=strict so no other origin can trigger a refresh. The
access token keeps travelling in the Authorization header, which is what keeps
the rest of the API free of CSRF surface."""
from fastapi import Response

from app.core.config import settings
from app.core.security import REFRESH_TOKEN_EXPIRE_DAYS

REFRESH_COOKIE_NAME = "sovren_refresh"
_COOKIE_PATH = "/api/auth"


def set_refresh_cookie(response: Response, token: str) -> None:
    """Secure comes from config rather than the request scheme: see the
    comment on `cookie_secure`. Read at call time, not import time, so tests
    can flip it."""
    response.set_cookie(
        REFRESH_COOKIE_NAME,
        token,
        max_age=REFRESH_TOKEN_EXPIRE_DAYS * 24 * 60 * 60,
        httponly=True,
        samesite="strict",
        secure=settings.cookie_secure,
        path=_COOKIE_PATH,
    )


def clear_refresh_cookie(response: Response) -> None:
    response.delete_cookie(REFRESH_COOKIE_NAME, path=_COOKIE_PATH)
