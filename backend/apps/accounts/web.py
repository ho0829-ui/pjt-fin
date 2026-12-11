from __future__ import annotations

from typing import Any
from urllib.parse import urlsplit

from django.conf import settings

from apps.accounts.sessions import refresh_ttl_sec
from apps.common.exceptions import ErrorCode, Forbidden

REFRESH_COOKIE = "refresh_token"
AUTH_COOKIE_PATH = "/api/v1/auth"
OAUTH_STATE_COOKIE = "oauth_state"
OAUTH_STATE_COOKIE_PATH = "/api/v1/auth/google"
OAUTH_STATE_TTL_SEC = 10 * 60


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
    response.delete_cookie(
        REFRESH_COOKIE,
        path=AUTH_COOKIE_PATH,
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
    response.delete_cookie(
        OAUTH_STATE_COOKIE,
        path=OAUTH_STATE_COOKIE_PATH,
        samesite="Lax",
    )


def require_allowed_origin(request: Any) -> None:
    """CSRF guard for cookie-authenticated endpoints (Origin or fallback Referer)."""
    meta = getattr(request, "META", {}) or {}
    raw_origin = meta.get("HTTP_ORIGIN")
    if raw_origin is None:
        raw_referer = meta.get("HTTP_REFERER")
        candidate = (
            _origin_of(raw_referer) if isinstance(raw_referer, str) and raw_referer else None
        )
    else:
        candidate = _origin_of(raw_origin) if isinstance(raw_origin, str) else None

    if candidate is None or candidate not in allowed_origins():
        raise Forbidden(
            code=ErrorCode.FORBIDDEN,
            message="허용되지 않은 출처의 요청이에요.",
        )
