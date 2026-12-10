from datetime import UTC, datetime

import asyncpg
import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from tests.conftest import _to_asyncpg_dsn, run_alembic

from campus_common.db import create_engine
from campus_common.models import Base, GbEvent, GbParticipant, User

EXPECTED_TABLES: set[str] = {
    "users",
    "oauth_accounts",
    "buildings",
    "experiment_types",
    "experiments",
    "concepts",
    "concept_prerequisites",
    "experiment_concepts",
    "questions",
    "question_concepts",
    "experiment_progress",
    "quiz_attempts",
    "rag_chunks",
    "ta_semcache",
    "ta_messages",
    "agent_runs",
    "advisor_assignments",
    "review_schedules",
    "gb_events",
    "gb_questions",
    "gb_participants",
    "gb_answers",
    "posts",
    "post_tags",
    "comments",
    "post_likes",
    "conference_submissions",
}


def test_metadata_matches_27_spec_tables() -> None:
    actual = set(Base.metadata.tables.keys())
    assert len(actual) == 27
    assert actual == EXPECTED_TABLES

    for table_name, table in Base.metadata.tables.items():
        assert "created_at" in table.c, f"{table_name} missing created_at"
        assert "updated_at" in table.c, f"{table_name} missing updated_at"

    assert [col.name for col in Base.metadata.tables["experiment_types"].primary_key] == ["key"]


async def test_migrations_roundtrip_and_alembic_check(temp_database_url: str) -> None:
    up1 = run_alembic(temp_database_url, "upgrade", "head")
    assert up1.returncode == 0, up1.stderr

    check1 = run_alembic(temp_database_url, "check")
    assert check1.returncode == 0, check1.stdout + check1.stderr

    conn = await asyncpg.connect(_to_asyncpg_dsn(temp_database_url))
    try:
        tables = {
            row["tablename"]
            for row in await conn.fetch(
                "SELECT tablename FROM pg_tables WHERE schemaname = 'public'"
            )
        }
        assert EXPECTED_TABLES.issubset(tables)

        exts = {
            row["extname"]
            for row in await conn.fetch(
                "SELECT extname FROM pg_extension WHERE extname IN ('vector', 'pg_trgm')"
            )
        }
        assert exts == {"vector", "pg_trgm"}
    finally:
        await conn.close()

    down = run_alembic(temp_database_url, "downgrade", "base")
    assert down.returncode == 0, down.stderr

    conn = await asyncpg.connect(_to_asyncpg_dsn(temp_database_url))
    try:
        remaining = {
            row["tablename"]
            for row in await conn.fetch(
                "SELECT tablename FROM pg_tables WHERE schemaname = 'public'"
            )
        }
        assert remaining.isdisjoint(EXPECTED_TABLES)
    finally:
        await conn.close()

    up2 = run_alembic(temp_database_url, "upgrade", "head")
    assert up2.returncode == 0, up2.stderr

    check2 = run_alembic(temp_database_url, "check")
    assert check2.returncode == 0, check2.stdout + check2.stderr


async def test_db_constraints_enforced(temp_database_url: str) -> None:
    up = run_alembic(temp_database_url, "upgrade", "head")
    assert up.returncode == 0, up.stderr

    engine = create_engine(temp_database_url)
    session_factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    try:
        async with session_factory() as session:
            # Partial unique on lower(email) for active local accounts
            u1 = User(email="Test@Example.com", password_hash="hash1", nickname="user1")
            session.add(u1)
            await session.commit()

            # Duplicate local email (case-insensitive) fails
            session.add(User(email="test@example.com", password_hash="hash2", nickname="user2"))
            with pytest.raises(IntegrityError):
                await session.commit()
            await session.rollback()

            # Google-only account (password_hash IS NULL) with same email is allowed (D11)
            session.add(User(email="test@example.com", password_hash=None, nickname="google1"))
            await session.commit()

            # CheckConstraint on gb_participants (user_id XOR guest_id)
            event = GbEvent(title="Test Bell", scheduled_at=datetime.now(UTC))
            session.add(event)
            await session.flush()

            session.add(GbParticipant(event_id=event.id, user_id=None, guest_id=None))
            with pytest.raises(IntegrityError):
                await session.commit()
            await session.rollback()

            result = await session.execute(text("SELECT 1"))
            assert result.scalar_one() == 1
    finally:
        await engine.dispose()
