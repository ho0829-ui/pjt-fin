"""Core API repositories module for the `me` domain (docs/ownership.md)."""

from datetime import datetime

from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession

from campus_common.models import OAuthAccount, User


async def update_nickname(session: AsyncSession, user: User, nickname: str) -> None:
    user.nickname = nickname
    await session.flush()


async def soft_delete_user(session: AsyncSession, user: User, *, now: datetime) -> None:
    """Soft delete: keep the row (posts, records) but drop login identity and PII.

    email/password_hash -> NULL (the same email can sign up again) and the Google link is
    removed (the same Google account can sign up again as a new user).
    """
    user.deleted_at = now
    user.email = None
    user.password_hash = None
    await session.execute(delete(OAuthAccount).where(OAuthAccount.user_id == user.id))
    await session.flush()
