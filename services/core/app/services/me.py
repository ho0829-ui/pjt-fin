"""Core API services module for the `me` domain (docs/ownership.md)."""

import logging
from datetime import UTC, datetime

from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncSession

from app.repositories import me as me_repo
from app.security import sessions
from campus_common.models import User
from campus_common.redis import auth_fail_key

logger = logging.getLogger(__name__)


async def update_nickname(session: AsyncSession, user: User, nickname: str) -> User:
    await me_repo.update_nickname(session, user, nickname)
    await session.commit()
    await session.refresh(user)
    return user


async def delete_me(session: AsyncSession, redis: Redis, user: User) -> None:
    """Soft delete, then revoke every refresh session.

    Access tokens stop working at once: common auth loads ``deleted_at IS NULL`` per request.
    """
    email = user.email
    await me_repo.soft_delete_user(session, user, now=datetime.now(UTC))
    await session.commit()
    revoked = await sessions.revoke_all_sessions(redis, user.id)
    if email:
        await redis.delete(auth_fail_key(email))
    logger.info("account deleted user_id=%s revoked_sessions=%s", user.id, revoked)
