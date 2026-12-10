"""Core API repositories module for the `auth` domain (docs/ownership.md).

Local accounts = ``password_hash IS NOT NULL`` (matches the partial unique index
``uq_users_local_email``). Google accounts are found only through ``oauth_accounts``;
the two are never linked by email (D11).
"""

from collections.abc import Sequence
from datetime import datetime

from sqlalchemy import func, select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from campus_common.models import OAuthAccount, User

GOOGLE_PROVIDER = "google"


async def get_active_user(session: AsyncSession, user_id: int) -> User | None:
    stmt = select(User).where(User.id == user_id, User.deleted_at.is_(None))
    return (await session.execute(stmt)).scalar_one_or_none()


async def get_active_local_user_by_email(session: AsyncSession, email: str) -> User | None:
    stmt = select(User).where(
        func.lower(User.email) == email.lower(),
        User.password_hash.is_not(None),
        User.deleted_at.is_(None),
    )
    return (await session.execute(stmt)).scalar_one_or_none()


async def create_local_user(
    session: AsyncSession,
    *,
    email: str,
    password_hash: str,
    nickname: str,
) -> User:
    """Insert a local user and flush (IntegrityError on a taken email)."""
    user = User(email=email, password_hash=password_hash, nickname=nickname, role="researcher")
    session.add(user)
    await session.flush()
    await session.refresh(user)
    return user


async def mark_email_verified(session: AsyncSession, user: User, *, now: datetime) -> None:
    if user.email_verified_at is None:
        user.email_verified_at = now
        await session.flush()


async def set_password_hash(session: AsyncSession, user: User, password_hash: str) -> None:
    user.password_hash = password_hash
    await session.flush()


async def touch_last_login(session: AsyncSession, user: User, *, now: datetime) -> None:
    user.last_login_at = now
    await session.flush()


async def get_oauth_account(
    session: AsyncSession,
    provider: str,
    provider_user_id: str,
) -> OAuthAccount | None:
    stmt = select(OAuthAccount).where(
        OAuthAccount.provider == provider,
        OAuthAccount.provider_user_id == provider_user_id,
    )
    return (await session.execute(stmt)).scalar_one_or_none()


async def create_oauth_user(
    session: AsyncSession,
    *,
    provider: str,
    provider_user_id: str,
    email: str | None,
    nickname: str,
    email_verified_at: datetime | None,
) -> User:
    user = User(
        email=email,
        password_hash=None,
        nickname=nickname,
        role="researcher",
        email_verified_at=email_verified_at,
    )
    session.add(user)
    await session.flush()
    session.add(
        OAuthAccount(
            user_id=user.id,
            provider=provider,
            provider_user_id=provider_user_id,
            email=email,
        )
    )
    await session.flush()
    await session.refresh(user)
    return user


async def delete_oauth_account(session: AsyncSession, account: OAuthAccount) -> None:
    await session.delete(account)
    await session.flush()


async def upsert_load_test_users(
    session: AsyncSession,
    *,
    emails: Sequence[str],
    placeholder_hash: str,
    email_verified_at: datetime | None,
) -> list[int]:
    """Create-or-reuse load-test users (``ENV=test`` only) and return their ids in order."""
    rows = [
        {
            "email": email,
            "password_hash": placeholder_hash,
            "nickname": f"k6_{index:04d}",
            "role": "researcher",
            "email_verified_at": email_verified_at,
        }
        for index, email in enumerate(emails)
    ]
    stmt = (
        insert(User)
        .values(rows)
        .on_conflict_do_nothing(
            index_elements=[text("lower(email)")],
            index_where=text("password_hash IS NOT NULL AND deleted_at IS NULL"),
        )
    )
    await session.execute(stmt)
    found = await session.execute(
        select(User.id, User.email).where(
            func.lower(User.email).in_(list(emails)),
            User.password_hash.is_not(None),
            User.deleted_at.is_(None),
        )
    )
    by_email = {email.lower(): user_id for user_id, email in found.all()}
    if email_verified_at is not None:
        await session.execute(
            User.__table__.update()
            .where(User.id.in_(list(by_email.values())), User.email_verified_at.is_(None))
            .values(email_verified_at=email_verified_at)
        )
    return [by_email[email] for email in emails]
