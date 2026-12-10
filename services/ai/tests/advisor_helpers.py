"""Advisor (F-ADV) test environment: a cloned DB with seeded content, isolated Redis keys.

Same isolation as ``ta_env`` (tests/conftest.py): a throwaway ``campus_test_*`` clone of the
session template, a random far-future service date for daily keys (``advisor:runs``,
``ai:budget``) and random id floors for users and quiz attempts so
``advisor:reviewed:{attempt_id}``·``advisor:assessed:{attempt_id}`` cannot meet a key of
another run. Only those keys are
deleted afterwards — never FLUSHDB.
"""

from __future__ import annotations

import json
import secrets
from collections.abc import AsyncIterator, Iterable
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import uuid4

import asyncpg
import httpx
import pytest
from sqlalchemy import func, insert, select, text
from sqlalchemy.engine import make_url

from app.guard import quota
from app.main import app
from campus_common.config import get_settings
from campus_common.db import dispose_engine, get_session_factory
from campus_common.models.advisor import AdvisorAssignment, ReviewSchedule
from campus_common.models.ai import AgentRun
from campus_common.models.auth import User
from campus_common.models.campus import Building, Experiment, ExperimentType
from campus_common.models.concepts import Concept, ExperimentConcept
from campus_common.models.learning import QuizAttempt
from campus_common.models.quizzes import Question, QuestionConcept
from campus_common.redis import close_redis, get_redis

RUN = "/ai/v1/internal/advisor/run"
SCHEMA_DIR = (
    Path(__file__).resolve().parents[3] / "docs" / "openapi" / "schemas" / "experiment-types"
)
# Generated per run: nothing secret-looking in the repo (gitleaks).
INTERNAL_TOKEN = secrets.token_urlsafe(24)

CPU_BASE: dict[str, Any] = {
    "algorithm": "FCFS",
    "quantum": 2,
    "context_switch": 0,
    "processes": [
        {"id": "P1", "arrival": 0, "burst": 14},
        {"id": "P2", "arrival": 1, "burst": 3},
        {"id": "P3", "arrival": 2, "burst": 1},
        {"id": "P4", "arrival": 3, "burst": 1},
    ],
}
SJF_CONFIG = {**CPU_BASE, "algorithm": "SJF"}
RR_CONFIG = {
    **CPU_BASE,
    "algorithm": "RR",
    "quantum": 1,
    "processes": [{"id": f"P{i}", "arrival": 0, "burst": 4} for i in range(1, 5)],
}
MISCONCEPTIONS = [
    {
        "id": "sjf-always-optimal",
        "text": "SJF는 항상 평균 대기 시간이 가장 짧다",
        "config": SJF_CONFIG,
    },
    {"id": "rr-always-fast", "text": "RR은 항상 빠르다", "config": RR_CONFIG},
]
HASH_BASE = {
    "capacity": 8,
    "hash": "mod",
    "collision": "chaining",
    "max_load_factor": 0.75,
    "keys": [12, 7],
}


def schema(key: str) -> dict[str, Any]:
    return json.loads((SCHEMA_DIR / f"{key}.json").read_text(encoding="utf-8"))


@dataclass
class Seed:
    users: dict[str, int]
    experiments: dict[str, int]
    questions: dict[str, int]
    concepts: dict[str, int]


@dataclass
class AdvEnv:
    client: httpx.AsyncClient
    day: date
    seed: Seed
    attempt_floor: int
    attempts: list[int] = field(default_factory=list)

    async def run(
        self, body: dict[str, Any], *, token: str | None = INTERNAL_TOKEN
    ) -> httpx.Response:
        headers = {} if token is None else {"X-Internal-Token": token}
        return await self.client.post(RUN, json=body, headers=headers)

    async def attempt(
        self,
        user: str,
        question: str,
        *,
        correct: bool,
        answer: Any = "SJF",
        hint_level: int = 0,
        at: datetime | None = None,
    ) -> int:
        async with get_session_factory()() as session:
            values: dict[str, Any] = {
                "user_id": self.seed.users[user],
                "question_id": self.seed.questions[question],
                "context": "experiment",
                "answer": answer,
                "is_correct": correct,
                "hint_level": hint_level,
            }
            if at is not None:
                values["created_at"] = at
            attempt_id = (
                await session.execute(
                    insert(QuizAttempt).values(**values).returning(QuizAttempt.id)
                )
            ).scalar_one()
            await session.commit()
        self.attempts.append(attempt_id)
        return attempt_id

    async def run_attempt(self, user: str, attempt_id: int) -> httpx.Response:
        return await self.run(
            {"user_id": self.seed.users[user], "trigger": "attempt", "attempt_id": attempt_id}
        )


async def rows(model: Any, *where: Any) -> list[Any]:
    async with get_session_factory()() as session:
        return list(await session.scalars(select(model).where(*where)))


async def count(model: Any, *where: Any) -> int:
    async with get_session_factory()() as session:
        return int(await session.scalar(select(func.count()).select_from(model).where(*where)))


async def assignments(user_id: int) -> list[AdvisorAssignment]:
    return await rows(AdvisorAssignment, AdvisorAssignment.user_id == user_id)


async def reviews(user_id: int) -> dict[int, ReviewSchedule]:
    found = await rows(ReviewSchedule, ReviewSchedule.user_id == user_id)
    return {r.concept_id: r for r in found}


async def agent_runs(user_id: int) -> list[AgentRun]:
    return await rows(AgentRun, AgentRun.user_id == user_id)


async def seed(session: Any) -> Seed:
    await session.execute(
        insert(ExperimentType),
        [
            {"key": k, "name": k, "config_schema": schema(k)}
            for k in ("cpu_scheduler", "hash_table", "cache_toggle")
        ],
    )
    os_id = (
        await session.execute(
            insert(Building)
            .values(
                slug="os",
                kind="lab",
                name="운영체제",
                status="open",
                map_slot="lab-1",
                color="#4F7DF3",
                sort_order=1,
            )
            .returning(Building.id)
        )
    ).scalar_one()

    def experiment(slug: str, type_key: str, config: dict[str, Any], **extra: Any) -> Any:
        values = {
            "slug": slug,
            "building_id": os_id,
            "type_key": type_key,
            "title": slug,
            "config": config,
            "difficulty": 1,
            "content_path": f"content/os/{slug}.md",
            "content_hash": uuid4().hex,
            "status": "published",
            "sort_order": 1,
        }
        values.update(extra)
        return insert(Experiment).values(**values).returning(Experiment.id)

    experiments = {
        "cpu": (
            await session.execute(
                experiment("cpu", "cpu_scheduler", CPU_BASE, misconceptions=MISCONCEPTIONS)
            )
        ).scalar_one(),
        "cache": (
            await session.execute(
                experiment(
                    "cache", "cache_toggle", {"cache_enabled": True}, misconceptions=MISCONCEPTIONS
                )
            )
        ).scalar_one(),
        "draft": (
            await session.execute(
                experiment(
                    "draft",
                    "cpu_scheduler",
                    CPU_BASE,
                    misconceptions=MISCONCEPTIONS,
                    status="draft",
                )
            )
        ).scalar_one(),
        # The content's misconception config violates the schema (permanent failure).
        "broken": (
            await session.execute(
                experiment(
                    "broken",
                    "cpu_scheduler",
                    CPU_BASE,
                    misconceptions=[
                        {"id": "bad", "text": "잘못된 설정", "config": {**CPU_BASE, "quantum": 99}}
                    ],
                )
            )
        ).scalar_one(),
        "hash": (
            await session.execute(experiment("hash", "hash_table", HASH_BASE, sort_order=2))
        ).scalar_one(),
    }
    concepts = {}
    for slug in ("cpu-scheduling", "round-robin", "hashing"):
        concepts[slug] = (
            await session.execute(
                insert(Concept)
                .values(slug=slug, name=slug, building_id=os_id)
                .returning(Concept.id)
            )
        ).scalar_one()
    await session.execute(
        insert(ExperimentConcept),
        [
            {"experiment_id": experiments["cpu"], "concept_id": concepts["cpu-scheduling"]},
            {"experiment_id": experiments["cpu"], "concept_id": concepts["round-robin"]},
            {"experiment_id": experiments["cache"], "concept_id": concepts["cpu-scheduling"]},
            {"experiment_id": experiments["broken"], "concept_id": concepts["cpu-scheduling"]},
            {"experiment_id": experiments["draft"], "concept_id": concepts["cpu-scheduling"]},
            {"experiment_id": experiments["hash"], "concept_id": concepts["hashing"]},
        ],
    )

    def question(exp: str, key: str, misconception: str | None, kind: str = "predict") -> Any:
        return (
            insert(Question)
            .values(
                experiment_id=experiments[exp],
                key=key,
                kind=kind,
                body=f"{exp} {key} 본문",
                choices=None if kind == "ox" else ["RR", "SJF", "같다"],
                answer=True if kind == "ox" else "RR",
                hints=["h1", "h2", "h3"],
                explanation="해설",
                misconception=misconception,
                source="content",
                verified=True,
            )
            .returning(Question.id)
        )

    questions = {
        "q1": (await session.execute(question("cpu", "q1", "sjf-always-optimal"))).scalar_one(),
        "q2": (await session.execute(question("cpu", "q2", None))).scalar_one(),
        "q3": (await session.execute(question("cpu", "q3", "rr-always-fast", "ox"))).scalar_one(),
        "cache": (
            await session.execute(question("cache", "q1", "sjf-always-optimal"))
        ).scalar_one(),
        "draft": (
            await session.execute(question("draft", "q1", "sjf-always-optimal"))
        ).scalar_one(),
        "broken": (await session.execute(question("broken", "q1", "bad"))).scalar_one(),
        "hash": (await session.execute(question("hash", "q1", None))).scalar_one(),
    }
    # q1 → cpu-scheduling only; q2, q3 → none (falls back to the experiment's concepts)
    await session.execute(
        insert(QuestionConcept).values(
            question_id=questions["q1"], concept_id=concepts["cpu-scheduling"]
        )
    )
    now = datetime.now(UTC)
    users = {}
    for name, verified, deleted in (
        ("alice", True, False),
        ("bob", True, False),
        ("unverified", False, False),
        ("gone", True, True),
    ):
        users[name] = (
            await session.execute(
                insert(User)
                .values(
                    email=f"{name}-{uuid4().hex[:6]}@example.test",
                    nickname=name,
                    email_verified_at=now if verified else None,
                    deleted_at=now if deleted else None,
                )
                .returning(User.id)
            )
        ).scalar_one()
    return Seed(users=users, experiments=experiments, questions=questions, concepts=concepts)


async def _admin(url: str, sql: str) -> None:
    parsed = make_url(url).set(drivername="postgresql", database="postgres")
    conn = await asyncpg.connect(parsed.render_as_string(hide_password=False))
    try:
        await conn.execute(sql)
    finally:
        await conn.close()


async def _delete_keys(day: date, attempt_ids: Iterable[int]) -> None:
    redis = get_redis()
    stamp = day.strftime("%Y%m%d")
    doomed = [key async for key in redis.scan_iter(match=f"ai:*{stamp}", count=500)]
    doomed += [key async for key in redis.scan_iter(match=f"advisor:runs:*:{stamp}", count=500)]
    doomed += [f"advisor:{kind}:{a}" for a in attempt_ids for kind in ("reviewed", "assessed")]
    if doomed:
        await redis.delete(*doomed)


@asynccontextmanager
async def advisor_env(
    base_url: str, template: str, monkeypatch: pytest.MonkeyPatch, **env: str
) -> AsyncIterator[AdvEnv]:
    name = f"campus_test_{uuid4().hex[:12]}"
    await _admin(base_url, f'CREATE DATABASE "{name}" TEMPLATE "{template}"')
    url = make_url(base_url).set(database=name).render_as_string(hide_password=False)
    settings = {
        "DATABASE_URL": url,
        "INTERNAL_API_TOKEN": INTERNAL_TOKEN,
        "LLM_MODE": "mock",
        "LLM_MOCK_SCENARIO": "ok",
        "AI_DAILY_BUDGET_TOKENS": "",
        "ADVISOR_USER_DAILY_RUNS": "20",
        **env,
    }
    for key, value in settings.items():
        monkeypatch.setenv(key, value)
    get_settings.cache_clear()
    await dispose_engine()
    await close_redis()

    day = date(2200, 1, 1) + timedelta(days=secrets.randbelow(300 * 365))
    monkeypatch.setattr(quota, "today", lambda: day)
    attempt_floor = 10**9 + secrets.randbelow(10**12)
    async with get_session_factory()() as session:
        user_floor = 10**6 + secrets.randbelow(10**12)
        await session.execute(text(f"ALTER TABLE users ALTER COLUMN id RESTART WITH {user_floor}"))
        await session.execute(
            text(f"ALTER TABLE quiz_attempts ALTER COLUMN id RESTART WITH {attempt_floor}")
        )
        seeded = await seed(session)
        await session.commit()

    client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://ai.test")
    env_obj = AdvEnv(client=client, day=day, seed=seeded, attempt_floor=attempt_floor)
    try:
        yield env_obj
    finally:
        await client.aclose()
        try:
            await _delete_keys(day, range(attempt_floor, attempt_floor + 1000))
        finally:
            await close_redis()
            await dispose_engine()
            get_settings.cache_clear()
            await _admin(base_url, f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')
