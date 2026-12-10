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

            # Soft-deleted local user allows re-registration with the same email
            u1.deleted_at = datetime.now(UTC)
            await session.commit()
            u_rejoin = User(email="TEST@example.com", password_hash="hash3", nickname="rejoin")
            session.add(u_rejoin)
            await session.commit()
            await session.refresh(u_rejoin)
            u_rejoin_id = u_rejoin.id

            # CheckConstraint & partial UNIQUEs on gb_participants (user_id XOR guest_id)
            event = GbEvent(title="Test Bell", scheduled_at=datetime.now(UTC))
            session.add(event)
            await session.commit()
            await session.refresh(event)
            event_id = event.id

            # Both NULL fails CHECK
            session.add(GbParticipant(event_id=event_id, user_id=None, guest_id=None))
            with pytest.raises(IntegrityError):
                await session.commit()
            await session.rollback()

            # Both non-NULL fails CHECK
            guest_uuid = uuid4()
            session.add(GbParticipant(event_id=event_id, user_id=u_rejoin_id, guest_id=guest_uuid))
            with pytest.raises(IntegrityError):
                await session.commit()
            await session.rollback()

            # Partial UNIQUE (event_id, user_id)
            session.add(GbParticipant(event_id=event_id, user_id=u_rejoin_id, guest_id=None))
            await session.commit()
            session.add(GbParticipant(event_id=event_id, user_id=u_rejoin_id, guest_id=None))
            with pytest.raises(IntegrityError):
                await session.commit()
            await session.rollback()

            # Partial UNIQUE (event_id, guest_id)
            session.add(
                GbParticipant(
                    event_id=event_id,
                    user_id=None,
                    guest_id=guest_uuid,
                    guest_nickname="guest1",
                )
            )
            await session.commit()
            session.add(
                GbParticipant(
                    event_id=event_id,
                    user_id=None,
                    guest_id=guest_uuid,
                    guest_nickname="guest2",
                )
            )
            with pytest.raises(IntegrityError):
                await session.commit()
            await session.rollback()

            # Setup building, concept, experiment_type, experiment, post for post_tags & questions
            building = Building(
                slug="net",
                kind="lab",
                name="네트워크 연구동",
                status="open",
                map_slot="lab-2",
                theme="control_tower",
                color="#3B82F6",
            )
            exp_type = ExperimentType(
                key="tcp_flow",
                name="TCP 흐름 제어",
                config_schema={"type": "object"},
            )
            session.add_all([building, exp_type])
            await session.flush()

            concept = Concept(slug="tcp-cwnd", name="혼잡 윈도우", building_id=building.id)
            experiment = Experiment(
                slug="tcp-handshake",
                building_id=building.id,
                type_key=exp_type.key,
                title="TCP 핸드셰이크",
                config={},
                difficulty=1,
                content_path="content/network/tcp-handshake.md",
                content_hash="hash-tcp",
            )
            post = Post(
                user_id=u_rejoin_id,
                category="qna",
                title="질문",
                body="본문",
            )
            session.add_all([concept, experiment, post])
            await session.commit()
            await session.refresh(concept)
            await session.refresh(experiment)
            await session.refresh(post)
            concept_id = concept.id
            experiment_id = experiment.id
            post_id = post.id

            # post_tags CHECK: both NULL fails
            session.add(PostTag(post_id=post_id, concept_id=None, experiment_id=None))
            with pytest.raises(IntegrityError):
                await session.commit()
            await session.rollback()

            # post_tags CHECK: both non-NULL fails
            session.add(
                PostTag(post_id=post_id, concept_id=concept_id, experiment_id=experiment_id)
            )
            with pytest.raises(IntegrityError):
                await session.commit()
            await session.rollback()

            # post_tags CHECK: exactly one set succeeds
            session.add(PostTag(post_id=post_id, concept_id=concept_id, experiment_id=None))
            session.add(PostTag(post_id=post_id, concept_id=None, experiment_id=experiment_id))
            await session.commit()

            # questions UNIQUE (experiment_id, key)
            session.add(
                Question(
                    experiment_id=experiment_id,
                    key="q1",
                    kind="predict",
                    body="문제 1",
                    choices=["A", "B"],
                    answer="A",
                    hints=["h1", "h2", "h3"],
                    explanation="해설",
                    source="content",
                )
            )
            await session.commit()
            session.add(
                Question(
                    experiment_id=experiment_id,
                    key="q1",
                    kind="predict",
                    body="중복 키 문제",
                    choices=["A", "B"],
                    answer="B",
                    hints=["h1", "h2", "h3"],
                    explanation="해설",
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

            await session.refresh(progress)
            await session.refresh(attempt)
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


async def test_experiment_content_migration_roundtrip(temp_database_url: str) -> None:
    up1 = run_alembic(temp_database_url, "upgrade", "head")
    assert up1.returncode == 0, up1.stderr

    check1 = run_alembic(temp_database_url, "check")
    assert check1.returncode == 0, check1.stdout + check1.stderr

    engine = create_engine(temp_database_url)
    session_factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    try:
        async with session_factory() as session:
            building = Building(
                slug="db",
                kind="lab",
                name="데이터베이스 연구동",
                status="open",
                map_slot="lab-3",
                theme="archive",
                color="#10B981",
            )
            exp_type = ExperimentType(
                key="btree_index",
                name="B+Tree 인덱스",
                config_schema={"type": "object"},
            )
            session.add_all([building, exp_type])
            await session.flush()

            exp_default = Experiment(
                slug="btree-default",
                building_id=building.id,
                type_key=exp_type.key,
                title="기본 본문 실험",
                config={},
                difficulty=1,
                content_path="content/db/btree-default.md",
                content_hash="h1",
            )
            exp_with_body = Experiment(
                slug="btree-body",
                building_id=building.id,
                type_key=exp_type.key,
                title="본문 포함 실험",
                config={},
                difficulty=2,
                content="# B+Tree\n\n인덱스 탐색 원리를 실험합니다.",
                content_path="content/db/btree-body.md",
                content_hash="h2",
            )
            session.add_all([exp_default, exp_with_body])
            await session.commit()
            await session.refresh(exp_default)
            await session.refresh(exp_with_body)

            assert exp_default.content == ""
            assert exp_with_body.content == "# B+Tree\n\n인덱스 탐색 원리를 실험합니다."
    finally:
        await engine.dispose()

    down = run_alembic(temp_database_url, "downgrade", "0003_progress_attempt_nullable")
    assert down.returncode == 0, down.stderr

    conn = await asyncpg.connect(_to_asyncpg_dsn(temp_database_url))
    try:
        cols = {
            row["column_name"]
            for row in await conn.fetch(
                "SELECT column_name FROM information_schema.columns "
                "WHERE table_schema = 'public' AND table_name = 'experiments'"
            )
        }
        assert "content" not in cols
    finally:
        await conn.close()

    up2 = run_alembic(temp_database_url, "upgrade", "head")
    assert up2.returncode == 0, up2.stderr

    check2 = run_alembic(temp_database_url, "check")
    assert check2.returncode == 0, check2.stdout + check2.stderr


async def test_experiment_sources_migration_roundtrip(temp_database_url: str) -> None:
    up1 = run_alembic(temp_database_url, "upgrade", "head")
    assert up1.returncode == 0, up1.stderr

    engine = create_engine(temp_database_url)
    session_factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    sources = [
        {
            "title": "Scheduling (computing) - Wikipedia",
            "url": "https://en.wikipedia.org/wiki/Scheduling_(computing)",
            "license": "CC BY-SA 4.0",
        }
    ]
    try:
        async with session_factory() as session:
            building = Building(
                slug="os",
                kind="lab",
                name="운영체제 연구동",
                status="open",
                map_slot="lab-1",
                theme="factory",
                color="#F59E0B",
            )
            exp_type = ExperimentType(key="panel", name="일반 실험", config_schema={})
            session.add_all([building, exp_type])
            await session.flush()

            exp_default = Experiment(
                slug="no-sources",
                building_id=building.id,
                type_key=exp_type.key,
                title="출처 없음",
                config={},
                difficulty=1,
                content_path="content/os/no-sources.md",
                content_hash="h1",
            )
            exp_with_sources = Experiment(
                slug="with-sources",
                building_id=building.id,
                type_key=exp_type.key,
                title="출처 있음",
                config={},
                difficulty=1,
                sources=sources,
                content_path="content/os/with-sources.md",
                content_hash="h2",
            )
            session.add_all([exp_default, exp_with_sources])
            await session.commit()
            await session.refresh(exp_default)
            await session.refresh(exp_with_sources)

            assert exp_default.sources == []
            assert exp_with_sources.sources == sources
    finally:
        await engine.dispose()

    down = run_alembic(temp_database_url, "downgrade", "0004_experiment_content")
    assert down.returncode == 0, down.stderr

    conn = await asyncpg.connect(_to_asyncpg_dsn(temp_database_url))
    try:
        cols = {
            row["column_name"]
            for row in await conn.fetch(
                "SELECT column_name FROM information_schema.columns "
                "WHERE table_schema = 'public' AND table_name = 'experiments'"
            )
        }
        assert "sources" not in cols
        assert "content" in cols
    finally:
        await conn.close()

    up2 = run_alembic(temp_database_url, "upgrade", "head")
    assert up2.returncode == 0, up2.stderr

    check = run_alembic(temp_database_url, "check")
    assert check.returncode == 0, check.stdout + check.stderr
