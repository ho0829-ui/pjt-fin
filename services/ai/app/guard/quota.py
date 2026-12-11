"""TA request guards on Redis (D16, D36, 06-ai.md §4).

Order in ``/ta/chat``: per-minute limit → per-user daily limit → global daily budget →
semantic cache → LLM.

- Per minute: ``rl:ai_chat:{user_id}`` fixed window, ``AI_USER_RPM`` (empty = 10, 0 = off).
  429 ``RATE_LIMITED`` with ``Retry-After``.
- Per user per day: ``ai:usage:{user}:{YYYYMMDD KST}`` counts questions (cache hits too).
  Taken before the answer; refunded when no answer could be given (LLM failure, global
  budget), kept when the client disconnects. ``AI_USER_DAILY_LIMIT = 0`` refuses all.
- Global per day: ``ai:budget:{YYYYMMDD KST}`` sums TA tokens (chat in + out and the
  question embedding). A request is refused once the counter reaches
  ``AI_DAILY_BUDGET_TOKENS``; otherwise an estimate is reserved up front and corrected to
  the real count when the answer ends (soft cap: concurrent requests may pass it by their
  reservations). Empty = unlimited (local/test only — prod live refuses to start).
  ``LLM_MOCK_SCENARIO=budget_exceeded`` reports the budget as exceeded.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from redis.asyncio import Redis

from campus_common.config import Settings
from campus_common.rate_limit import RateLimitResult, enforce_rate_limit
from campus_common.redis import (
    AI_BUDGET_TTL_SEC,
    AI_USAGE_TTL_SEC,
    ai_budget_key,
    ai_usage_key,
)
from campus_common.time import service_date

RPM_SCOPE = "ai_chat"
DEFAULT_AI_USER_RPM = 10

# INCR; when that passes the limit, undo it. Returns {allowed (1/0), count after}.
_TAKE_SCRIPT = """
local count = redis.call('INCR', KEYS[1])
if redis.call('TTL', KEYS[1]) < 0 then
  redis.call('EXPIRE', KEYS[1], ARGV[2])
end
if count > tonumber(ARGV[1]) then
  count = redis.call('DECR', KEYS[1])
  return {0, count}
end
return {1, count}
"""

# DECR but never below zero.
_REFUND_SCRIPT = """
local count = tonumber(redis.call('GET', KEYS[1]) or '0')
if count > 0 then
  return redis.call('DECR', KEYS[1])
end
return count
"""

# Refuse when the counter already reached the limit (limit < 0 = unlimited); else INCRBY.
_RESERVE_SCRIPT = """
local limit = tonumber(ARGV[1])
local current = tonumber(redis.call('GET', KEYS[1]) or '0')
if limit >= 0 and current >= limit then
  return -1
end
local total = redis.call('INCRBY', KEYS[1], ARGV[2])
if redis.call('TTL', KEYS[1]) < 0 then
  redis.call('EXPIRE', KEYS[1], ARGV[3])
end
return total
"""

# INCRBY delta, but never below zero (e.g. the key expired or was reset meanwhile).
_ADJUST_SCRIPT = """
local current = tonumber(redis.call('GET', KEYS[1]) or '0')
local delta = tonumber(ARGV[1])
if current + delta < 0 then
  delta = -current
end
local total = redis.call('INCRBY', KEYS[1], delta)
if redis.call('TTL', KEYS[1]) < 0 then
  redis.call('EXPIRE', KEYS[1], ARGV[2])
end
return total
"""


def today() -> date:
    """Service date (KST) for the daily keys. Tests patch this to isolate their keys."""
    return service_date()


def user_rpm(settings: Settings) -> int:
    return DEFAULT_AI_USER_RPM if settings.ai_user_rpm is None else settings.ai_user_rpm


def mock_budget_exceeded(settings: Settings) -> bool:
    return settings.llm_mode == "mock" and settings.llm_mock_scenario == "budget_exceeded"


async def enforce_rpm(redis: Redis, user_id: int, settings: Settings) -> RateLimitResult | None:
    return await enforce_rate_limit(redis, RPM_SCOPE, user_id, user_rpm(settings))


async def take_daily_question(redis: Redis, user_id: int, limit: int, day: date) -> bool:
    if limit <= 0:
        return False
    allowed, _count = await redis.eval(
        _TAKE_SCRIPT, 1, ai_usage_key(user_id, day), str(limit), str(AI_USAGE_TTL_SEC)
    )
    return bool(int(allowed))


async def refund_daily_question(redis: Redis, user_id: int, day: date) -> None:
    await redis.eval(_REFUND_SCRIPT, 1, ai_usage_key(user_id, day))


async def daily_used(redis: Redis, user_id: int, day: date) -> int:
    value = await redis.get(ai_usage_key(user_id, day))
    return int(value) if value else 0


@dataclass(slots=True)
class BudgetReservation:
    day: date
    reserved: int
    settled: bool = False


async def reserve_budget(
    redis: Redis, settings: Settings, amount: int, day: date
) -> BudgetReservation | None:
    """Reserve ``amount`` tokens, or ``None`` when today's budget is used up."""
    if mock_budget_exceeded(settings):
        return None
    limit = settings.ai_daily_budget_tokens
    total = await redis.eval(
        _RESERVE_SCRIPT,
        1,
        ai_budget_key(day),
        str(-1 if limit is None else limit),
        str(max(0, amount)),
        str(AI_BUDGET_TTL_SEC),
    )
    if int(total) < 0:
        return None
    return BudgetReservation(day=day, reserved=max(0, amount))


async def settle_budget(redis: Redis, reservation: BudgetReservation, actual: int) -> None:
    """Replace the reservation with the real token count (0 = full refund). Idempotent."""
    if reservation.settled:
        return
    reservation.settled = True
    delta = max(0, actual) - reservation.reserved
    if delta:
        await redis.eval(
            _ADJUST_SCRIPT,
            1,
            ai_budget_key(reservation.day),
            str(delta),
            str(AI_BUDGET_TTL_SEC),
        )


async def budget_exceeded(redis: Redis, settings: Settings, day: date) -> bool:
    if mock_budget_exceeded(settings):
        return True
    limit = settings.ai_daily_budget_tokens
    if limit is None:
        return False
    value = await redis.get(ai_budget_key(day))
    return (int(value) if value else 0) >= limit
