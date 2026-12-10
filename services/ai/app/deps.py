"""AI service auth dependencies (06-ai.md 공통, 04-api.md §0).

Guests hold an opaque ``guest_token`` (``POST /auth/guest``), not an access JWT. A guest
that sends it as ``Authorization: Bearer <guest_token>`` gets 403 ``GUEST_NOT_ALLOWED`` while
``guest:{token}`` exists in Redis; an expired guest token is just an invalid token (401).
Access JWTs always contain dots and guest tokens never do, so only dot-less bearer values
cost a Redis lookup.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import Depends, Request

from campus_common.auth import get_current_user, require_verified_user
from campus_common.errors import AppError, ErrorCode
from campus_common.models.auth import User
from campus_common.redis import get_redis, guest_key

GUEST_TOKEN_MAX_LEN = 256
GUEST_NOT_ALLOWED_MESSAGE = "게스트 계정은 AI 조교를 사용할 수 없어요. 로그인해 주세요."


async def reject_guest(request: Request) -> None:
    raw = request.headers.get("authorization")
    if not raw:
        return
    scheme, _, value = raw.partition(" ")
    token = value.strip()
    if scheme.lower() != "bearer" or not token or "." in token:
        return
    if len(token) > GUEST_TOKEN_MAX_LEN:
        return
    if await get_redis().exists(guest_key(token)):
        raise AppError(ErrorCode.GUEST_NOT_ALLOWED, 403, GUEST_NOT_ALLOWED_MESSAGE)


async def require_ai_login(
    _guest: Annotated[None, Depends(reject_guest)],
    user: Annotated[User, Depends(get_current_user)],
) -> User:
    """Logged-in user (guests 403, anonymous 401). For history and usage lookups."""
    return user


async def require_ta_user(
    _guest: Annotated[None, Depends(reject_guest)],
    user: Annotated[User, Depends(require_verified_user)],
) -> User:
    """Logged-in user with a verified email (guests 403, unverified 403, anonymous 401)."""
    return user
