"""HTTP-side helpers for auth: cookies and the same-origin (CSRF) check.

Refresh cookie: HttpOnly, SameSite=Lax, Path=/api/v1/auth (never sent to other APIs),
Secure whenever ``DOMAIN`` is https (plain-http localhost keeps working in dev).
"""

from urllib.parse import urlsplit

from fastapi import Request, Response

from app.security.tokens import refresh_ttl_sec
from campus_common import AppError, ErrorCode, get_settings
from campus_common.redis import AUTH_OAUTH_TTL_SEC

AUTH_COOKIE_PATH = "/api/v1/auth"
REFRESH_COOKIE = "refresh_token"
OAUTH_STATE_COOKIE = "oauth_state"
OAUTH_STATE_COOKIE_PATH = "/api/v1/auth/google"


def _origin_of(url: str) -> str | None:
    parts = urlsplit(url.strip())
    if not parts.scheme or not parts.netloc:
        return None
    return f"{parts.scheme}://{parts.netloc}".lower()


def site_origin() -> str:
    origin = _origin_of(get_settings().domain)
    if origin is None:
        raise RuntimeError("DOMAIN must be an absolute URL")
    return origin


def site_url(path: str) -> str:
    return f"{get_settings().domain.rstrip('/')}{path}"


def cookie_secure() -> bool:
    return urlsplit(get_settings().domain).scheme == "https"


def set_refresh_cookie(response: Response, token: str) -> None:
    response.set_cookie(
        REFRESH_COOKIE,
        token,
        max_age=refresh_ttl_sec(),
        path=AUTH_COOKIE_PATH,
        secure=cookie_secure(),
        httponly=True,
        samesite="lax",
    )


def clear_refresh_cookie(response: Response) -> None:
    response.delete_cookie(
        REFRESH_COOKIE,
        path=AUTH_COOKIE_PATH,
        secure=cookie_secure(),
        httponly=True,
        samesite="lax",
    )


def set_oauth_state_cookie(response: Response, state: str) -> None:
    response.set_cookie(
        OAUTH_STATE_COOKIE,
        state,
        max_age=AUTH_OAUTH_TTL_SEC,
        path=OAUTH_STATE_COOKIE_PATH,
        secure=cookie_secure(),
        httponly=True,
        samesite="lax",
    )


def clear_oauth_state_cookie(response: Response) -> None:
    response.delete_cookie(
        OAUTH_STATE_COOKIE,
        path=OAUTH_STATE_COOKIE_PATH,
        secure=cookie_secure(),
        httponly=True,
        samesite="lax",
    )


async def require_same_origin(request: Request) -> None:
    """CSRF guard for cookie-authenticated endpoints (on top of SameSite=Lax).

    The request's ``Origin`` (or ``Referer`` when a browser omits Origin) must equal the
    origin of ``DOMAIN``. Missing or different -> 403 FORBIDDEN.
    """
    raw = request.headers.get("origin")
    if raw is None:
        referer = request.headers.get("referer")
        candidate = _origin_of(referer) if referer else None
    else:
        # An opaque "null" origin (sandboxed frame, cross-origin redirect) never matches.
        candidate = _origin_of(raw)
    if candidate is None or candidate != site_origin():
        raise AppError(ErrorCode.FORBIDDEN, 403, "허용되지 않은 출처의 요청이에요.")


def clear_refresh_cookie_headers() -> dict[str, str]:
    """``Set-Cookie`` that removes the refresh cookie, for error responses (AppError headers)."""
    scratch = Response()
    clear_refresh_cookie(scratch)
    return {"Set-Cookie": scratch.headers["set-cookie"]}
