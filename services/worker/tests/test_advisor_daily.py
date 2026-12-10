"""Advisor daily job (KST 06:00): slot rule, missed day, one Worker (lock), expire overdue,
due users only, failure backoff / give-up, SIGTERM (isolated Redis keys, throwaway DB)."""

import asyncio
import json
import secrets
from collections.abc import AsyncIterator
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import Any
from uuid import uuid4

import httpx
import pytest
from redis.asyncio import Redis
from tests.content_helpers import fetch

from app.advisor import daily
from app.advisor.daily import (
    LOCK_TTL_MS,
    MAX_PASSES,
    RETRY_DELAY_SEC,
    DailyKeys,
    ScheduleCaller,
    next_slot_at,
    run_daily_loop,
    run_daily_once,
    slot_date,
)
from app.ai_client import ADVISOR_RUN_PATH, AdvisorRun, AiClient, AiServiceError
from campus_common.config import get_settings
from campus_common.db import get_session_factory
from campus_common.models import (
    AdvisorAssignment,
    Building,
    Concept,
    Experiment,
    ExperimentType,
    ReviewSchedule,
    User,
)

# 2026-12-11 06:30 KST — slot 2026-12-11; tomorrow 0:00 KST = 2026-12-11T15:00Z
NOW = datetime(2026, 12, 10, 21, 30, tzinfo=UTC)
SLOT = date(2026, 12, 11)
TOMORROW0 = datetime(2026, 12, 11, 15, 0, tzinfo=UTC)


def test_slot_date_uses_kst_six_am() -> None:
    assert slot_date(datetime(2026, 12, 10, 20, 59, 59, tzinfo=UTC)) == date(2026, 12, 10)
    assert slot_date(datetime(2026, 12, 10, 21, 0, tzinfo=UTC)) == date(2026, 12, 11)  # 06:00
    assert slot_date(datetime(2026, 12, 10, 15, 0, tzinfo=UTC)) == date(2026, 12, 10)  # 00:00
    assert slot_date(NOW) == SLOT
    assert next_slot_at(NOW) == datetime(2026, 12, 11, 21, 0, tzinfo=UTC)


@pytest.fixture
async def redis() -> AsyncIterator[Redis]:
    client = Redis.from_url(get_settings().redis_url.get_secret_value(), decode_responses=True)
    yield client
    await client.aclose()


@pytest.fixture
async def keys(redis: Redis) -> AsyncIterator[DailyKeys]:
    keys = DailyKeys(f"test:advisor:daily:{uuid4().hex[:12]}")
    yield keys
    leftovers = [k async for k in redis.scan_iter(f"{keys.prefix}:*")]
    if leftovers:
        await redis.delete(*leftovers)


@dataclass
class Seed:
    due: int  # verified, review due today (overdue too)
    due_later_today: int  # verified, due at 23:59 KST
    not_due: int  # verified, due tomorrow
    unverified: int
    withdrawn: int
    overdue_task: int
    open_task: int
    done_task: int


async def _seed() -> Seed:
    async with get_session_factory()() as s:
        b = Building(
            slug="os", kind="lab", name="운영체제", status="open", map_slot="lab-1", color="#4F7DF3"
        )
        s.add_all([b, ExperimentType(key="cpu_scheduler", name="CPU", config_schema={})])
        users = {
            name: User(
                email=f"{name}@example.com",
                nickname=name,
                email_verified_at=None if name == "unverified" else NOW,
                deleted_at=NOW if name == "withdrawn" else None,
            )
            for name in ("due", "later", "not_due", "unverified", "withdrawn")
        }
        s.add_all(users.values())
        await s.flush()
        exp = Experiment(
            slug="cpu-scheduling",
            building_id=b.id,
            type_key="cpu_scheduler",
            title="CPU",
            config={},
            difficulty=1,
            content_path="content/os/cpu.md",
            content_hash=secrets.token_hex(32),
            status="published",
        )
        c1 = Concept(slug="rr", name="RR", building_id=b.id)
        c2 = Concept(slug="sjf", name="SJF", building_id=b.id)
        s.add_all([exp, c1, c2])
        await s.flush()
        when = {
            "due": [TOMORROW0 - timedelta(days=3), TOMORROW0 + timedelta(days=2)],
            "later": [TOMORROW0 - timedelta(seconds=1)],
            "not_due": [TOMORROW0],
            "unverified": [TOMORROW0 - timedelta(days=1)],
            "withdrawn": [TOMORROW0 - timedelta(days=1)],
        }
        for name, times in when.items():
            for concept, at in zip((c1, c2), times, strict=False):
                s.add(
                    ReviewSchedule(user_id=users[name].id, concept_id=concept.id, next_review_at=at)
                )

        def task(status: str, due_at: datetime) -> AdvisorAssignment:
            return AdvisorAssignment(
                user_id=users["due"].id,
                experiment_id=exp.id,
                kind="review",
                simulator_config={},
                reason="복습",
                status=status,
                due_at=due_at,
            )

        overdue = task("assigned", NOW - timedelta(seconds=1))
        open_task = task("assigned", NOW + timedelta(hours=1))
        done = task("done", NOW - timedelta(days=1))
        s.add_all([overdue, open_task, done])
        await s.commit()
        return Seed(
            due=users["due"].id,
            due_later_today=users["later"].id,
            not_due=users["not_due"].id,
            unverified=users["unverified"].id,
            withdrawn=users["withdrawn"].id,
            overdue_task=overdue.id,
            open_task=open_task.id,
            done_task=done.id,
        )


class FakeAdvisor:
    def __init__(self) -> None:
        self.users: list[int] = []
        self.fail: dict[int, Exception] = {}
        self.on_call: Any = None

    async def __call__(self, user_id: int) -> AdvisorRun:
        self.users.append(user_id)
        if self.on_call is not None:
            await self.on_call(user_id)
        if user_id in self.fail:
            raise self.fail[user_id]
        return AdvisorRun(
            status="completed", reason=None, agent_run_id=1, assignment_ids=[1], reviews_updated=0
        )


async def _statuses() -> dict[int, str]:
    return {r[0]: r[1] for r in await fetch("SELECT id, status FROM advisor_assignments")}


async def test_runs_once_per_slot_expires_and_calls_due_users(
    db_url: str, redis: Redis, keys: DailyKeys
) -> None:
    seed = await _seed()
    ai = FakeAdvisor()
    stop = asyncio.Event()

    report = await run_daily_once(redis, stop=stop, call=ai, keys=keys, now=NOW)

    assert report.status == "done"
    assert report.expired == 1
    assert sorted(ai.users) == sorted([seed.due, seed.due_later_today])
    assert report.users == 2 and report.runs == {"completed": 2}
    assert await _statuses() == {
        seed.overdue_task: "expired",
        seed.open_task: "assigned",
        seed.done_task: "done",
    }
    assert await redis.get(keys.last) == SLOT.isoformat()
    assert await redis.get(keys.lock) is None  # released

    # Same slot again (this Worker or another): nothing runs
    again = await run_daily_once(redis, stop=stop, call=ai, keys=keys, now=NOW + timedelta(hours=5))
    assert again.status == "up_to_date"
    assert len(ai.users) == 2


async def test_next_day_runs_again_and_before_six_does_not(
    db_url: str, redis: Redis, keys: DailyKeys
) -> None:
    await _seed()
    ai = FakeAdvisor()
    stop = asyncio.Event()
    await redis.set(keys.last, SLOT.isoformat())
    # 2026-12-12 05:59 KST: still the 12-11 slot
    early = datetime(2026, 12, 11, 20, 59, tzinfo=UTC)
    assert (await run_daily_once(redis, stop=stop, call=ai, keys=keys, now=early)).status == (
        "up_to_date"
    )
    # 06:00 KST
    report = await run_daily_once(
        redis, stop=stop, call=ai, keys=keys, now=early + timedelta(minutes=1)
    )
    assert report.status == "done" and report.slot == date(2026, 12, 12)
    assert await redis.get(keys.last) == "2026-12-12"


async def test_missed_days_run_once_at_next_start(
    db_url: str, redis: Redis, keys: DailyKeys
) -> None:
    await _seed()
    ai = FakeAdvisor()
    stop = asyncio.Event()
    await redis.set(keys.last, (SLOT - timedelta(days=3)).isoformat())  # down for 3 days
    # Worker starts at 03:00 KST (before 06:00): yesterday's slot is still missing → run now
    start = NOW + timedelta(hours=20, minutes=30)  # 2026-12-12 03:00 KST
    assert slot_date(start) == SLOT
    reports = []
    for minutes in (0, 1, 2):
        reports.append(
            await run_daily_once(
                redis, stop=stop, call=ai, keys=keys, now=start + timedelta(minutes=minutes)
            )
        )
    assert [r.status for r in reports] == ["done", "up_to_date", "up_to_date"]
    assert await redis.get(keys.last) == SLOT.isoformat()


async def test_first_start_without_marker_runs(db_url: str, redis: Redis, keys: DailyKeys) -> None:
    await _seed()
    report = await run_daily_once(
        redis, stop=asyncio.Event(), call=FakeAdvisor(), keys=keys, now=NOW
    )
    assert report.status == "done"


async def test_only_one_worker_runs_the_job(db_url: str, redis: Redis, keys: DailyKeys) -> None:
    await _seed()
    entered = asyncio.Event()
    release = asyncio.Event()
    first, second = FakeAdvisor(), FakeAdvisor()

    async def slow(user_id: int) -> None:
        entered.set()
        await release.wait()

    first.on_call = slow
    stop = asyncio.Event()
    task = asyncio.create_task(run_daily_once(redis, stop=stop, call=first, keys=keys, now=NOW))
    await asyncio.wait_for(entered.wait(), timeout=5)
    other = await run_daily_once(redis, stop=stop, call=second, keys=keys, now=NOW)
    assert other.status == "locked" and second.users == []
    release.set()
    assert (await task).status == "done"
    # The lock was taken but the slot finished in between: re-checked after the lock
    await redis.delete(keys.lock)
    assert (await run_daily_once(redis, stop=stop, call=second, keys=keys, now=NOW)).status == (
        "up_to_date"
    )


async def test_rejected_user_is_skipped_and_the_pass_still_finishes(
    db_url: str, redis: Redis, keys: DailyKeys
) -> None:
    seed = await _seed()
    ai = FakeAdvisor()
    ai.fail[seed.due] = AiServiceError("x", status=400, code="VALIDATION_FAILED")
    report = await run_daily_once(redis, stop=asyncio.Event(), call=ai, keys=keys, now=NOW)
    assert report.status == "done"
    assert report.rejected == 1 and report.runs == {"completed": 1}


async def test_transient_failure_backs_off_then_gives_up(
    db_url: str, redis: Redis, keys: DailyKeys
) -> None:
    seed = await _seed()
    ai = FakeAdvisor()
    ai.fail[seed.due] = AiServiceError("x", status=503, code="AI_UNAVAILABLE")
    stop = asyncio.Event()

    first = await run_daily_once(redis, stop=stop, call=ai, keys=keys, now=NOW)
    assert (first.status, first.error) == ("failed", "AiServiceError")
    assert first.expired == 1  # step 1 committed; step 2 is retried later
    assert await redis.get(keys.last) is None
    ttl_ms = await redis.pttl(keys.lock)
    assert LOCK_TTL_MS > RETRY_DELAY_SEC * 1000 >= ttl_ms > 0  # the lock is the backoff
    assert (await run_daily_once(redis, stop=stop, call=ai, keys=keys, now=NOW)).status == "locked"

    statuses = []
    for _ in range(MAX_PASSES - 1):
        await redis.delete(keys.lock)  # the backoff elapsed
        statuses.append(
            (await run_daily_once(redis, stop=stop, call=ai, keys=keys, now=NOW)).status
        )
    assert statuses[-1] == "gave_up" and statuses[:-1] == ["failed"] * (MAX_PASSES - 2)
    assert await redis.get(keys.last) == SLOT.isoformat()
    assert await redis.get(keys.lock) is None
    assert 0 < await redis.ttl(keys.fails(SLOT)) <= 2 * 24 * 3600


async def test_db_failure_is_a_failed_pass(
    db_url: str, redis: Redis, keys: DailyKeys, monkeypatch: pytest.MonkeyPatch
) -> None:
    class OperationalError(Exception):
        pass

    async def broken(*args: Any, **kwargs: Any) -> int:
        raise OperationalError("password=hunter2")

    monkeypatch.setattr(daily, "expire_overdue", broken)
    report = await run_daily_once(
        redis, stop=asyncio.Event(), call=FakeAdvisor(), keys=keys, now=NOW
    )
    assert (report.status, report.error) == ("failed", "OperationalError")


async def test_stop_ends_the_pass_without_marking_the_slot(
    db_url: str, redis: Redis, keys: DailyKeys, monkeypatch: pytest.MonkeyPatch
) -> None:
    await _seed()
    monkeypatch.setattr(daily, "CONCURRENCY", 1)
    stop = asyncio.Event()
    ai = FakeAdvisor()

    async def sigterm(user_id: int) -> None:
        stop.set()

    ai.on_call = sigterm
    report = await run_daily_once(redis, stop=stop, call=ai, keys=keys, now=NOW)
    assert report.status == "stopped"
    assert len(ai.users) == 1  # the next user was not called
    assert await redis.get(keys.last) is None
    assert await redis.get(keys.lock) is None  # the next start runs it


async def test_lost_lock_stops_without_marking(
    db_url: str, redis: Redis, keys: DailyKeys, monkeypatch: pytest.MonkeyPatch
) -> None:
    await _seed()
    monkeypatch.setattr(daily, "USER_BATCH", 1)
    ai = FakeAdvisor()

    async def steal(user_id: int) -> None:
        await redis.set(keys.lock, "someone-else")  # ours expired and another Worker took it

    ai.on_call = steal
    report = await run_daily_once(redis, stop=asyncio.Event(), call=ai, keys=keys, now=NOW)
    assert report.status == "lock_lost"
    assert len(ai.users) == 1
    assert await redis.get(keys.lock) == "someone-else"  # not deleted by us
    assert await redis.get(keys.last) is None


async def test_users_are_paged_by_id(
    db_url: str, redis: Redis, keys: DailyKeys, monkeypatch: pytest.MonkeyPatch
) -> None:
    seed = await _seed()
    monkeypatch.setattr(daily, "USER_BATCH", 1)
    ai = FakeAdvisor()
    report = await run_daily_once(redis, stop=asyncio.Event(), call=ai, keys=keys, now=NOW)
    assert report.status == "done"
    assert ai.users == sorted([seed.due, seed.due_later_today])
    assert await redis.pttl(keys.lock) == -2  # released after the extensions


async def test_daily_loop_runs_once_then_waits_and_stops(
    db_url: str, redis: Redis, keys: DailyKeys
) -> None:
    await _seed()
    stop = asyncio.Event()
    built: list[Any] = []

    class FakeCaller(FakeAdvisor):
        def __init__(self, stop_event: asyncio.Event) -> None:
            super().__init__()
            self.closed = False
            built.append(self)

        async def aclose(self) -> None:
            self.closed = True
            if len(built) == 2:
                stop.set()

    reports = await asyncio.wait_for(
        run_daily_loop(
            redis,
            stop=stop,
            keys=keys,
            call_factory=FakeCaller,  # type: ignore[arg-type]
            check_interval_sec=0.01,
            clock=lambda: NOW,
        ),
        timeout=10,
    )
    assert [r.status for r in reports] == ["done"]  # the 2nd check was up to date
    assert all(c.closed for c in built)
    assert len(built[0].users) == 2 and built[1].users == []


async def test_daily_loop_survives_redis_errors(redis: Redis, keys: DailyKeys) -> None:
    stop = asyncio.Event()
    calls = 0

    class Broken:
        async def get(self, key: str) -> None:
            nonlocal calls
            calls += 1
            if calls == 2:
                stop.set()
            from redis.exceptions import ConnectionError as RedisConnectionError

            raise RedisConnectionError("down")

    reports = await asyncio.wait_for(
        run_daily_loop(Broken(), stop=stop, keys=keys, check_interval_sec=0.01),  # type: ignore[arg-type]
        timeout=5,
    )
    assert reports == [] and calls == 2


async def test_schedule_caller_posts_schedule_trigger() -> None:
    token = secrets.token_urlsafe(16)
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(
            200,
            json={
                "data": {
                    "agent_run_id": None,
                    "status": "skipped",
                    "reason": "duplicate",
                    "assignment_ids": [],
                    "reviews_updated": 0,
                    "tokens": 0,
                }
            },
        )

    built: list[dict[str, Any]] = []

    def factory(**kwargs: Any) -> AiClient:
        built.append(kwargs)
        return AiClient(
            "http://ai.internal:8001", token, transport=httpx.MockTransport(handler), **kwargs
        )

    caller = ScheduleCaller(asyncio.Event(), factory=factory)
    run = await caller(12)
    await caller.aclose()
    assert (run.status, run.reason, run.agent_run_id) == ("skipped", "duplicate", None)
    assert "max_retries" not in built[0]  # the client's own retries (no stream behind it)
    assert requests[0].url.path == ADVISOR_RUN_PATH
    assert requests[0].headers["X-Internal-Token"] == token
    assert json.loads(requests[0].content) == {"user_id": 12, "trigger": "schedule"}
