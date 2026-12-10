"""Advisor daily job (KST 06:00): expire overdue tasks, then `trigger=schedule` per user.

Slot: the most recent KST 06:00 at or before now — its service date is the slot id. The job
runs when `{prefix}:last` (the last finished slot) is older than the current slot, so a
Worker that was down at 06:00 runs it once at its next start (several missed days → once).

One Worker only: `SET {prefix}:lock <token> NX PX` (compare-and-delete release, extended
while the job runs), and `{prefix}:last` is checked again after the lock is taken.

Steps (both idempotent, so a repeated pass is harmless):
1. `assigned` tasks with `due_at` < now → `expired` (batches of 1,000, `SKIP LOCKED`).
2. Email-verified active users with a review due before tomorrow 0:00 KST (D36) →
   AI `POST /internal/advisor/run {user_id, trigger: "schedule"}` (4 at a time). The AI
   decides per user (at most one open review task, `skipped duplicate` otherwise).

A 400/422 for one user is logged and skipped. A transient failure (DB, AI down after the
client's own retries, token unset) ends the pass: the lock is kept for `RETRY_DELAY_SEC` as
the backoff (no Worker retries sooner), and after `MAX_PASSES` failed passes the slot is
marked finished anyway (`gave_up`, logged) so a broken day does not hammer the AI forever.
SIGTERM (`stop`) ends the pass between users; the in-flight AI call ends at once.
"""

import asyncio
import logging
import secrets
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta

from redis.asyncio import Redis
from redis.exceptions import RedisError
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.advisor.consumer import ADVISOR_READ_TIMEOUT_SEC, PERMANENT_STATUS
from app.ai_client import AdvisorRun, AiClient, AiServiceError, AiServiceStopped
from campus_common.db import get_session_factory
from campus_common.time import service_date, service_timezone, utc_now

logger = logging.getLogger("app.advisor.daily")

DAILY_PREFIX = "advisor:daily"
DAILY_HOUR_KST = 6
LOCK_TTL_MS = 10 * 60 * 1000
RETRY_DELAY_SEC = 5 * 60
MAX_PASSES = 3
FAILS_TTL_SEC = 2 * 24 * 3600
CHECK_INTERVAL_SEC = 60.0
EXPIRE_BATCH = 1_000
USER_BATCH = 500
CONCURRENCY = 4

_RELEASE = """
if redis.call('GET', KEYS[1]) == ARGV[1] then return redis.call('DEL', KEYS[1]) end
return 0
"""
_EXTEND = """
if redis.call('GET', KEYS[1]) == ARGV[1] then return redis.call('PEXPIRE', KEYS[1], ARGV[2]) end
return 0
"""

_EXPIRE_SQL = text(
    """
    WITH due AS (
        SELECT id FROM advisor_assignments
        WHERE status = 'assigned' AND due_at < :now
        ORDER BY id
        LIMIT :batch
        FOR UPDATE SKIP LOCKED
    )
    UPDATE advisor_assignments a
    SET status = 'expired', updated_at = now()
    FROM due WHERE a.id = due.id
    """
)
_USERS_SQL = text(
    """
    SELECT DISTINCT r.user_id
    FROM review_schedules r
    JOIN users u ON u.id = r.user_id
    WHERE r.next_review_at < :before
      AND u.email_verified_at IS NOT NULL
      AND u.deleted_at IS NULL
      AND r.user_id > :after
    ORDER BY r.user_id
    LIMIT :batch
    """
)

ScheduleCall = Callable[[int], Awaitable[AdvisorRun]]


class LockLost(Exception):
    """Another Worker holds the lock now (ours expired): stop without marking the slot."""


@dataclass(frozen=True)
class DailyKeys:
    prefix: str = DAILY_PREFIX

    @property
    def last(self) -> str:
        return f"{self.prefix}:last"

    @property
    def lock(self) -> str:
        return f"{self.prefix}:lock"

    def fails(self, slot: date) -> str:
        return f"{self.prefix}:fails:{slot.isoformat()}"


@dataclass
class DailyReport:
    slot: date
    status: str  # up_to_date | locked | done | failed | gave_up | stopped | lock_lost
    expired: int = 0
    users: int = 0
    runs: dict[str, int] = field(default_factory=dict)  # AI status → count
    rejected: int = 0  # 400/422 for one user (skipped)
    error: str | None = None


def slot_date(now: datetime) -> date:
    """Service date of the most recent KST 06:00 at or before `now`."""
    local = now.astimezone(service_timezone())
    return local.date() if local.hour >= DAILY_HOUR_KST else local.date() - timedelta(days=1)


def next_slot_at(now: datetime) -> datetime:
    """The next KST 06:00 after `now` (for logs)."""
    day = slot_date(now) + timedelta(days=1)
    return datetime.combine(day, time(DAILY_HOUR_KST), tzinfo=service_timezone())


def _kst_midnight(day: date) -> datetime:
    return datetime.combine(day, time.min, tzinfo=service_timezone())


async def expire_overdue(
    factory: async_sessionmaker[AsyncSession], now: datetime, *, batch: int | None = None
) -> int:
    batch = batch or EXPIRE_BATCH
    total = 0
    while True:
        async with factory() as session:
            result = await session.execute(_EXPIRE_SQL, {"now": now, "batch": batch})
            await session.commit()
        count = int(getattr(result, "rowcount", 0) or 0)
        total += count
        if count < batch:
            return total


async def due_users(
    factory: async_sessionmaker[AsyncSession],
    before: datetime,
    *,
    after: int = 0,
    batch: int | None = None,
) -> list[int]:
    batch = batch or USER_BATCH
    async with factory() as session:
        rows = await session.execute(_USERS_SQL, {"before": before, "after": after, "batch": batch})
        return [int(r[0]) for r in rows]


class ScheduleCaller:
    """Default `ScheduleCall`: one AI client per pass, created on first use (no client — and no
    token needed — when nobody is due). The client keeps its own retries (429/502/503/504,
    connection errors) since a daily pass has no stream redelivery behind it."""

    def __init__(self, stop: asyncio.Event, factory: Callable[..., AiClient] | None = None):
        self._stop = stop
        self._factory = factory or AiClient.from_settings
        self._client: AiClient | None = None

    async def __call__(self, user_id: int) -> AdvisorRun:
        if self._client is None:
            self._client = self._factory(stop=self._stop, read_timeout_sec=ADVISOR_READ_TIMEOUT_SEC)
        return await self._client.advisor_run(user_id=user_id, trigger="schedule")

    async def aclose(self) -> None:
        if self._client is not None:
            await self._client.aclose()
            self._client = None


async def _release(redis: Redis, keys: DailyKeys, token: str) -> None:
    await redis.eval(_RELEASE, 1, keys.lock, token)  # type: ignore[misc]


async def _extend(redis: Redis, keys: DailyKeys, token: str, ttl_ms: int) -> bool:
    return bool(await redis.eval(_EXTEND, 1, keys.lock, token, str(ttl_ms)))  # type: ignore[misc]


async def _run_users(
    redis: Redis,
    keys: DailyKeys,
    token: str,
    report: DailyReport,
    *,
    factory: async_sessionmaker[AsyncSession],
    before: datetime,
    call: ScheduleCall,
    stop: asyncio.Event,
) -> None:
    """Call the AI for every due user. Raises on a transient failure (ends the pass)."""
    gate = asyncio.Semaphore(CONCURRENCY)
    failure: list[BaseException] = []

    async def one(user_id: int) -> None:
        async with gate:
            if failure or stop.is_set():
                return
            try:
                run = await call(user_id)
            except AiServiceStopped:
                return
            except AiServiceError as exc:
                if exc.status in PERMANENT_STATUS:
                    report.rejected += 1
                    logger.warning("advisor daily user rejected (http_%s %s)", exc.status, exc.code)
                    return
                failure.append(exc)
                return
            except Exception as exc:  # unexpected client error: treat as transient
                failure.append(exc)
                return
            report.runs[run.status] = report.runs.get(run.status, 0) + 1

    after = 0
    while not stop.is_set():
        users = await due_users(factory, before, after=after)
        if not users:
            return
        report.users += len(users)
        await asyncio.gather(*(one(u) for u in users))
        if failure:
            raise failure[0]
        if not await _extend(redis, keys, token, LOCK_TTL_MS):
            raise LockLost()
        after = users[-1]


async def run_daily_once(
    redis: Redis,
    *,
    stop: asyncio.Event,
    call: ScheduleCall,
    keys: DailyKeys | None = None,
    now: datetime | None = None,
    factory: async_sessionmaker[AsyncSession] | None = None,
) -> DailyReport:
    """One check: run the job if the current slot is not finished and the lock is free."""
    keys = keys or DailyKeys()
    now = now or utc_now()
    slot = slot_date(now)
    report = DailyReport(slot=slot, status="up_to_date")
    last = await redis.get(keys.last)
    if last is not None and last >= slot.isoformat():
        return report
    token = secrets.token_hex(16)
    if not await redis.set(keys.lock, token, nx=True, px=LOCK_TTL_MS):
        report.status = "locked"
        return report
    last = await redis.get(keys.last)  # another Worker may have finished it just now
    if last is not None and last >= slot.isoformat():
        await _release(redis, keys, token)
        return report
    factory = factory or get_session_factory()
    try:
        report.expired = await expire_overdue(factory, now)
        before = _kst_midnight(service_date(now) + timedelta(days=1))
        await _run_users(
            redis, keys, token, report, factory=factory, before=before, call=call, stop=stop
        )
    except LockLost:
        report.status = "lock_lost"
        return report
    except RedisError:
        raise  # the loop logs it; the lock expires on its own (TTL)
    except Exception as exc:  # DB, AI down after retries, token unset
        report.error = type(exc).__name__
        fails = int(await redis.incr(keys.fails(slot)))
        await redis.expire(keys.fails(slot), FAILS_TTL_SEC)
        if fails >= MAX_PASSES:
            report.status = "gave_up"
            await redis.set(keys.last, slot.isoformat())
            await _release(redis, keys, token)
        else:
            report.status = "failed"
            await _extend(redis, keys, token, RETRY_DELAY_SEC * 1000)  # lock = backoff
        return report
    if stop.is_set():
        report.status = "stopped"
        await _release(redis, keys, token)
        return report
    report.status = "done"
    await redis.set(keys.last, slot.isoformat())
    await _release(redis, keys, token)
    return report


async def run_daily_loop(
    redis: Redis,
    *,
    stop: asyncio.Event,
    keys: DailyKeys | None = None,
    call_factory: Callable[[asyncio.Event], ScheduleCaller] = ScheduleCaller,
    check_interval_sec: float = CHECK_INTERVAL_SEC,
    clock: Callable[[], datetime] = utc_now,
) -> list[DailyReport]:
    """Check every `check_interval_sec` until `stop`; returns the reports of passes that ran."""
    keys = keys or DailyKeys()
    ran: list[DailyReport] = []
    logger.info("advisor daily loop started prefix=%s", keys.prefix)
    while not stop.is_set():
        caller = call_factory(stop)
        try:
            report = await run_daily_once(redis, stop=stop, call=caller, keys=keys, now=clock())
        except (RedisError, OSError) as exc:
            logger.warning("advisor daily check failed (%s)", type(exc).__name__)
        else:
            if report.status not in {"up_to_date", "locked"}:
                ran.append(report)
                logger.log(
                    logging.INFO if report.status == "done" else logging.WARNING,
                    "advisor daily slot=%s status=%s expired=%d users=%d runs=%s rejected=%d "
                    "error=%s next=%s",
                    report.slot.isoformat(),
                    report.status,
                    report.expired,
                    report.users,
                    ",".join(f"{k}:{v}" for k, v in sorted(report.runs.items())) or "-",
                    report.rejected,
                    report.error or "-",
                    next_slot_at(clock()).isoformat(),
                )
        finally:
            await caller.aclose()
        try:
            await asyncio.wait_for(stop.wait(), timeout=check_interval_sec)
        except TimeoutError:
            pass
    logger.info("advisor daily loop stopped passes=%d", len(ran))
    return ran
