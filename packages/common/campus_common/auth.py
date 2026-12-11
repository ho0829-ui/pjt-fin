"""Authentication and internal-API FastAPI dependencies.

Access JWT contract (issued by F-AUTH, verified here):
- Algorithm: HS256 only (signed with ``JWT_SECRET``), leeway <= 10s.
- Required claims:
  - ``sub``: stringified integer ``users.id``
  - ``exp``: expiration timestamp
  - ``iat``: issued-at timestamp
  - ``type``: must be ``"access"`` (missing or any other value -> 401 ``AUTH_REQUIRED``)
- ``role`` and ``email_verified_at`` are NOT trusted from the token; every request
  loads the active user row (``deleted_at IS NULL``) from ``users`` so role changes
  and verification updates take effect immediately.
"""

import hmac
from typing import Annotated

import jwt
from fastapi import Depends, Header, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from campus_common.config import get_settings
from campus_common.db import get_session
from campus_common.errors import AppError, ErrorCode
from campus_common.models.auth import User

JWT_ALGORITHM = "HS256"
JWT_LEEWAY_SEC = 10
_INT64_MAX = (1 << 63) - 1

_bearer_scheme = HTTPBearer(auto_error=False)


def decode_access_token(token: str) -> int:
    """Decode and validate an HS256 access token, returning the numeric user ID."""
    secret = get_settings().jwt_secret
    if secret is None or not secret.get_secret_value():
        raise RuntimeError("JWT_SECRET is not configured")

    secret_value = secret.get_secret_value()
    try:
        payload = jwt.decode(
            token,
            secret_value,
            algorithms=[JWT_ALGORITHM],
            leeway=JWT_LEEWAY_SEC,
            options={"require": ["sub", "exp", "iat", "type"]},
        )
    except jwt.ExpiredSignatureError as exc:
        try:
            expired_payload = jwt.decode(
                token,
                secret_value,
                algorithms=[JWT_ALGORITHM],
                options={
                    "verify_exp": False,
                    "require": ["sub", "exp", "iat", "type"],
                },
            )
        except jwt.InvalidTokenError as inner_exc:
            raise AppError(
                ErrorCode.AUTH_REQUIRED,
                401,
                "로그인이 필요해요.",
            ) from inner_exc
        if expired_payload.get("type") != "access":
            raise AppError(
                ErrorCode.AUTH_REQUIRED,
                401,
                "로그인이 필요해요.",
            ) from exc
        raise AppError(
            ErrorCode.AUTH_TOKEN_EXPIRED,
            401,
            "로그인이 만료되었어요.",
        ) from exc
    except jwt.InvalidTokenError as exc:
        raise AppError(
            ErrorCode.AUTH_REQUIRED,
            401,
            "로그인이 필요해요.",
        ) from exc

    if payload.get("type") != "access":
        raise AppError(ErrorCode.AUTH_REQUIRED, 401, "로그인이 필요해요.")

    sub = payload.get("sub")
    if not isinstance(sub, str) or not sub.isascii() or not sub.isdigit():
        raise AppError(ErrorCode.AUTH_REQUIRED, 401, "로그인이 필요해요.")

    user_id = int(sub)
    if not (1 <= user_id <= _INT64_MAX):
        raise AppError(ErrorCode.AUTH_REQUIRED, 401, "로그인이 필요해요.")
    return user_id


async def get_current_user_optional(
    request: Request,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer_scheme)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> User | None:
    """Return the authenticated active User, or None when no Authorization header is sent.

    If an Authorization header is explicitly present but invalid or expired, raises 401
    so the frontend can trigger a refresh flow.
    """
    raw_auth = request.headers.get("authorization")
    if raw_auth is None:
        return None

    if credentials is None or credentials.scheme.lower() != "bearer" or not credentials.credentials:
        raise AppError(ErrorCode.AUTH_REQUIRED, 401, "로그인이 필요해요.")

    user_id = decode_access_token(credentials.credentials)
    stmt = select(User).where(User.id == user_id, User.deleted_at.is_(None))
    result = await session.execute(stmt)
    user = result.scalar_one_or_none()
    if user is None:
        raise AppError(ErrorCode.AUTH_REQUIRED, 401, "로그인이 필요해요.")
    return user


async def get_current_user(
    user: Annotated[User | None, Depends(get_current_user_optional)],
) -> User:
    """Require an authenticated active User (401 AUTH_REQUIRED otherwise)."""
    if user is None:
        raise AppError(ErrorCode.AUTH_REQUIRED, 401, "로그인이 필요해요.")
    return user


async def require_verified_user(
    user: Annotated[User, Depends(get_current_user)],
) -> User:
    """Require an authenticated user with verified email (403 EMAIL_NOT_VERIFIED)."""
    if user.email_verified_at is None:
        raise AppError(ErrorCode.EMAIL_NOT_VERIFIED, 403, "이메일 인증이 필요해요.")
    return user


async def require_admin(
    user: Annotated[User, Depends(get_current_user)],
) -> User:
    """Require an authenticated admin user (403 FORBIDDEN)."""
    if user.role != "admin":
        raise AppError(ErrorCode.FORBIDDEN, 403, "접근 권한이 없어요.")
    return user


async def require_internal_token(
    x_internal_token: Annotated[str | None, Header(alias="X-Internal-Token")] = None,
) -> None:
    """Protect /internal/* endpoints with X-Internal-Token (D30).

    Always returns 403 FORBIDDEN when INTERNAL_API_TOKEN is empty/unset or mismatches.
    Compared as bytes: `compare_digest(str, str)` raises TypeError for non-ASCII text, and
    ASGI decodes header bytes as latin-1, so a header like b"abc\xff" would become a 500.
    `surrogatepass` makes the encoding total (any str), so it can never raise either.
    """
    configured = get_settings().internal_api_token
    expected = configured.get_secret_value() if configured is not None else ""
    if (
        not expected
        or not x_internal_token
        or not hmac.compare_digest(
            x_internal_token.encode("utf-8", "surrogatepass"),
            expected.encode("utf-8", "surrogatepass"),
        )
    ):
        raise AppError(ErrorCode.FORBIDDEN, 403, "접근 권한이 없어요.")
