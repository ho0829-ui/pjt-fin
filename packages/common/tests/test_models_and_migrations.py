from datetime import UTC, datetime
from uuid import uuid4

import asyncpg
import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from tests.conftest import _to_asyncpg_dsn, run_alembic

from campus_common.db import create_engine
from campus_common.models import (
    Base,
    Building,
    Concept,
    Experiment,
    ExperimentProgress,
    ExperimentType,
    GbEvent,
    GbParticipant,
    Post,
    PostTag,
    Question,
    QuizAttempt,
    User,
)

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

            # Soft-deleted local user allows re-registering the same email
            u1.deleted_at = datetime.now(UTC)
            await session.commit()
            u_re = User(email="test@example.com", password_hash="hash3", nickname="reuser")
            session.add(u_re)
            await session.commit()
            u_re_id = u_re.id

            # CheckConstraint on gb_participants (user_id XOR guest_id): neither & both fail
            event = GbEvent(title="Test Bell", scheduled_at=datetime.now(UTC))
            session.add(event)
            await session.commit()
            event_id = event.id

            session.add(GbParticipant(event_id=event_id, user_id=None, guest_id=None))
            with pytest.raises(IntegrityError):
                await session.commit()
            await session.rollback()

            gid = uuid4()
            session.add(GbParticipant(event_id=event_id, user_id=u_re_id, guest_id=gid))
            with pytest.raises(IntegrityError):
                await session.commit()
            await session.rollback()

            # Partial UNIQUE on gb_participants: (event_id, user_id) & (event_id, guest_id)
            session.add(GbParticipant(event_id=event_id, user_id=u_re_id, guest_id=None))
            await session.commit()
            session.add(GbParticipant(event_id=event_id, user_id=u_re_id, guest_id=None))
            with pytest.raises(IntegrityError):
                await session.commit()
            await session.rollback()

            session.add(
                GbParticipant(
                    event_id=event_id,
                    user_id=None,
                    guest_id=gid,
                    guest_nickname="guest1",
                )
            )
            await session.commit()
            session.add(
                GbParticipant(
                    event_id=event_id,
                    user_id=None,
                    guest_id=gid,
                    guest_nickname="guest2",
                )
            )
            with pytest.raises(IntegrityError):
                await session.commit()
            await session.rollback()

            # CheckConstraint on post_tags (concept_id XOR experiment_id) & questions UNIQUE
            building = Building(
                slug="os-c",
                kind="lab",
                name="OS",
                status="open",
                map_slot="lab-1",
                theme="engine_room",
                color="#F28C38",
            )
            exp_type = ExperimentType(
                key="panel",
                name="Panel",
                config_schema={"type": "object"},
            )
            session.add_all([building, exp_type])
            await session.flush()

            concept = Concept(slug="proc-c", name="프로세스", building_id=building.id)
            exp = Experiment(
                slug="exp-c",
                building_id=building.id,
                type_key=exp_type.key,
                title="실험",
                config={"steps": [{"title": "t", "body": "b"}]},
                difficulty=1,
                content="## 개념 소개\n테스트 본문",
                content_path="content/os/exp-c.md",
                content_hash="h1",
            )
            post = Post(user_id=u_re_id, category="question", title="질문", body="본문")
            session.add_all([concept, exp, post])
            await session.commit()
            concept_id, exp_id, post_id = concept.id, exp.id, post.id

            session.add(PostTag(post_id=post_id, concept_id=None, experiment_id=None))
            with pytest.raises(IntegrityError):
                await session.commit()
            await session.rollback()

            session.add(PostTag(post_id=post_id, concept_id=concept_id, experiment_id=exp_id))
            with pytest.raises(IntegrityError):
                await session.commit()
            await session.rollback()

            session.add(
                Question(
                    experiment_id=exp_id,
                    key="q1",
                    kind="ox",
                    body="O/X?",
                    choices=None,
                    answer=True,
                    hints=["h1", "h2", "h3"],
                    explanation="e",
                    source="content",
                )
            )
            await session.commit()
            session.add(
                Question(
                    experiment_id=exp_id,
                    key="q1",
                    kind="ox",
                    body="중복 키",
                    choices=None,
                    answer=False,
                    hints=["h1", "h2", "h3"],
                    explanation="e",
                    source="content",
                )
            )
            with pytest.raises(IntegrityError):
                await session.commit()
            await session.rollback()

            result = await session.execute(text("SELECT 1"))
            assert result.scalar_one() == 1
    finally:
        await engine.dispose()


async def test_progress_best_score_and_attempt_elapsed_ms_nullable_and_roundtrip(
    temp_database_url: str,
) -> None:
    up1 = run_alembic(temp_database_url, "upgrade", "head")
    assert up1.returncode == 0, up1.stderr

    engine = create_engine(temp_database_url)
    session_factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    try:
        async with session_factory() as session:
            user = User(email="nullable@example.com", password_hash="h", nickname="nulluser")
            building = Building(
                slug="os",
                kind="lab",
                name="운영체제 연구동",
                status="open",
                map_slot="lab-1",
                theme="engine_room",
                color="#F28C38",
            )
            exp_type = ExperimentType(
                key="cpu_scheduler",
                name="CPU 스케줄링",
                config_schema={"type": "object"},
            )
            session.add_all([user, building, exp_type])
            await session.flush()

            experiment = Experiment(
                slug="cpu-scheduling",
                building_id=building.id,
                type_key=exp_type.key,
                title="CPU 스케줄링 실험실",
                config={"algorithm": "FCFS"},
                difficulty=2,
                content_path="content/os/cpu-scheduling.md",
                content_hash="abc123",
            )
            session.add(experiment)
            await session.flush()

            question = Question(
                experiment_id=experiment.id,
                key="q1",
                kind="predict",
                body="테스트 문제",
                choices=["RR", "SJF"],
                answer="RR",
                hints=["h1", "h2", "h3"],
                explanation="해설",
                source="content",
            )
            session.add(question)
            await session.flush()

            progress = ExperimentProgress(
                user_id=user.id,
                experiment_id=experiment.id,
            )
            attempt = QuizAttempt(
                user_id=user.id,
                question_id=question.id,
                context="experiment",
                answer="RR",
                is_correct=True,
            )
            session.add_all([progress, attempt])
            await session.commit()

            await session.refresh(experiment)
            await session.refresh(progress)
            await session.refresh(attempt)
            assert experiment.content == ""
            assert progress.best_score is None
            assert progress.attempts == 0
            assert attempt.elapsed_ms is None
    finally:
        await engine.dispose()

    down = run_alembic(temp_database_url, "downgrade", "0002_ai_vector_tables")
    assert down.returncode == 0, down.stderr

    up2 = run_alembic(temp_database_url, "upgrade", "head")
    assert up2.returncode == 0, up2.stderr

    check = run_alembic(temp_database_url, "check")
    assert check.returncode == 0, check.stdout + check.stderr
