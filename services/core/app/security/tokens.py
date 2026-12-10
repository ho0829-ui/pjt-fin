"""Access / refresh JWT issuing (HS256, ``JWT_SECRET``).

Access claims follow the D35 contract exactly: ``sub`` (user id string), ``iat``, ``exp``,
``type="access"``. Verification lives in ``campus_common.auth.decode_access_token``.

Refresh tokens carry ``type="refresh"`` (so the access decoder rejects them) plus the
refresh session id ``sid`` and the rotating ``jti`` stored in ``auth:refresh:{sid}``.
"""

import secrets
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import jwt

from campus_common import get_settings
from campus_common.auth import JWT_ALGORITHM, JWT_LEEWAY_SEC

ACCESS_TOKEN_TYPE = "access"
REFRESH_TOKEN_TYPE = "refresh"


def _secret() -> str:
    secret = get_settings().jwt_secret
    value = secret.get_secret_value() if secret is not None else ""
    if not value:
        raise RuntimeError("JWT_SECRET is not configured")
    return value


def new_token_id() -> str:
    return secrets.token_urlsafe(16)


def access_ttl_sec() -> int:
    return get_settings().jwt_access_ttl_min * 60


def refresh_ttl_sec() -> int:
    return get_settings().jwt_refresh_ttl_days * 24 * 60 * 60


def issue_access_token(user_id: int, *, ttl_sec: int | None = None) -> tuple[str, int]:
    """Return ``(token, expires_in_sec)`` for a D35 access token."""
    ttl = access_ttl_sec() if ttl_sec is None else ttl_sec
    now = datetime.now(UTC)
    payload = {
        "sub": str(user_id),
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(seconds=ttl)).timestamp()),
        "type": ACCESS_TOKEN_TYPE,
    }
    return jwt.encode(payload, _secret(), algorithm=JWT_ALGORITHM), ttl


def issue_refresh_token(user_id: int, sid: str, jti: str) -> str:
    now = datetime.now(UTC)
    payload = {
        "sub": str(user_id),
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(seconds=refresh_ttl_sec())).timestamp()),
        "type": REFRESH_TOKEN_TYPE,
        "sid": sid,
        "jti": jti,
    }
    return jwt.encode(payload, _secret(), algorithm=JWT_ALGORITHM)


@dataclass(frozen=True)
class RefreshClaims:
    user_id: int
    sid: str
    jti: str


def decode_refresh_token(token: str | None, *, verify_exp: bool = True) -> RefreshClaims | None:
    """Return the refresh claims, or None for a missing/forged/expired/wrong-type token."""
    if not token:
        return None
    try:
        payload = jwt.decode(
            token,
            _secret(),
            algorithms=[JWT_ALGORITHM],
            leeway=JWT_LEEWAY_SEC,
            options={
                "require": ["sub", "exp", "iat", "type", "sid", "jti"],
                "verify_exp": verify_exp,
            },
        )
    except jwt.InvalidTokenError:
        return None
    if payload.get("type") != REFRESH_TOKEN_TYPE:
        return None
    sub, sid, jti = payload.get("sub"), payload.get("sid"), payload.get("jti")
    if not (isinstance(sub, str) and sub.isascii() and sub.isdigit()):
        return None
    if not (isinstance(sid, str) and sid and isinstance(jti, str) and jti):
        return None
    return RefreshClaims(user_id=int(sub), sid=sid, jti=jti)
