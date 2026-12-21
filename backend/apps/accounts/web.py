from __future__ import annotations

from typing import Any
from urllib.parse import urlsplit

from django.conf import settings

from apps.accounts.sessions import refresh_ttl_sec
from apps.common.exceptions import ErrorCode, Forbidden


def slot_cookie_name(base: str, slot: object) -> str:
    """Per-worktree cookie name: slot 0 (prod·CI default) keeps `base`, slot N gets `{base}_sN`.

    Cookies are scoped by host, not port, so every local worktree slot (`localhost:5173`,
    `localhost:5183`, …) would otherwise share one `refresh_token` cookie in the same browser.
    A login or rotation in one slot then overwrites the other slot's cookie, whose next refresh
    is rejected (`MISSING`) and whose 401 response clears the cookie for every slot.
    """
    try:
        number = int(str(slot).strip())
    except (TypeError, ValueError):
        number = 0
    return f"{base}_s{number}" if number > 0 else base


_WORKTREE_SLOT = getattr(settings, "WORKTREE_SLOT", 0)

REFRESH_COOKIE = slot_cookie_name("refresh_token", _WORKTREE_SLOT)
AUTH_COOKIE_PATH = "/api/v1/auth"
OAUTH_STATE_COOKIE = slot_cookie_name("oauth_state", _WORKTREE_SLOT)
OAUTH_STATE_COOKIE_PATH = "/api/v1/auth/google"
OAUTH_STATE_TTL_SEC = 10 * 60
_EXPIRED_COOKIE_DATE = "Thu, 01 Jan 1970 00:00:00 GMT"


def _origin_of(url: str) -> str | None:
    parts = urlsplit(url.strip())
    if not parts.scheme or not parts.netloc:
        return None
    return f"{parts.scheme}://{parts.netloc}".lower()


def allowed_origins() -> set[str]:
    origins: set[str] = set()
    for raw in getattr(settings, "CORS_ALLOWED_ORIGINS", []):
        origin = _origin_of(raw)
        if origin:
            origins.add(origin)
    domain_origin = _origin_of(getattr(settings, "DOMAIN", ""))
    if domain_origin:
        origins.add(domain_origin)
    return origins


def site_url(path: str) -> str:
    return f"{settings.DOMAIN.rstrip('/')}{path}"


def cookie_secure() -> bool:
    return bool(getattr(settings, "AUTH_COOKIE_SECURE", False))


def set_refresh_cookie(response: Any, token: str) -> None:
    response.set_cookie(
        REFRESH_COOKIE,
        token,
        max_age=refresh_ttl_sec(),
        path=AUTH_COOKIE_PATH,
        secure=cookie_secure(),
        httponly=True,
        samesite="Lax",
    )


def clear_refresh_cookie(response: Any) -> None:
    response.set_cookie(
        REFRESH_COOKIE,
        "",
        max_age=0,
        expires=_EXPIRED_COOKIE_DATE,
        path=AUTH_COOKIE_PATH,
        secure=cookie_secure(),
        httponly=True,
        samesite="Lax",
    )


def set_oauth_state_cookie(response: Any, state: str) -> None:
    response.set_cookie(
        OAUTH_STATE_COOKIE,
        state,
        max_age=OAUTH_STATE_TTL_SEC,
        path=OAUTH_STATE_COOKIE_PATH,
        secure=cookie_secure(),
        httponly=True,
        samesite="Lax",
    )


def clear_oauth_state_cookie(response: Any) -> None:
    response.set_cookie(
        OAUTH_STATE_COOKIE,
        "",
        max_age=0,
        expires=_EXPIRED_COOKIE_DATE,
        path=OAUTH_STATE_COOKIE_PATH,
        secure=cookie_secure(),
        httponly=True,
        samesite="Lax",
    )


def require_allowed_origin(request: Any) -> None:
    """Strict Origin guard for cookie-authenticated endpoints (no Referer fallback, L1)."""
    meta = getattr(request, "META", {}) or {}
    raw_origin = meta.get("HTTP_ORIGIN")
    candidate = _origin_of(raw_origin) if isinstance(raw_origin, str) else None

    if candidate is None or candidate not in allowed_origins():
        raise Forbidden(
            code=ErrorCode.FORBIDDEN,
            message="허용되지 않은 출처의 요청이에요.",
        )


def reject_disallowed_origin_if_present(request: Any) -> None:
    """Defense-in-depth Origin check: if Origin header is present, it must be allowed (M1)."""
    meta = getattr(request, "META", {}) or {}
    if "HTTP_ORIGIN" not in meta:
        return
    raw_origin = meta.get("HTTP_ORIGIN")
    candidate = _origin_of(raw_origin) if isinstance(raw_origin, str) else None
    if candidate is None or candidate not in allowed_origins():
        raise Forbidden(
            code=ErrorCode.FORBIDDEN,
            message="허용되지 않은 출처의 요청이에요.",
        )
