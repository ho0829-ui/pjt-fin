"""Global daily AI token budget on Redis: ``ai:budget:{YYYYMMDD KST}`` (TTL 2 days, D61)."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import UTC, date, datetime

from redis.asyncio import Redis

from app.config import Settings, get_settings
from app.redis_store import rkey

logger = logging.getLogger(__name__)

AI_BUDGET_TTL_SEC = 2 * 24 * 60 * 60  # 2 days (03-database.md)

# Atomic soft-cap reservation:
# If limit >= 0 and current >= limit -> refuse (-1) without incrementing.
# Otherwise INCRBY estimated amount and set 2-day TTL when missing.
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

# Atomic settlement/refund: INCRBY delta clamped so counter never drops below 0.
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


def service_date(now: datetime | None = None, *, settings: Settings | None = None) -> date:
    """Return KST service date matching Django's ``apps.common.time.service_date()``."""
    cfg = settings if settings is not None else get_settings()
    current = datetime.now(UTC) if now is None else now
    if current.tzinfo is None:
        raise ValueError("now must be timezone-aware")
    return current.astimezone(cfg.timezone()).date()


def ai_budget_key(day: date | None = None, *, settings: Settings | None = None) -> str:
    cfg = settings if settings is not None else get_settings()
    target_day = service_date(settings=cfg) if day is None else day
    return rkey("ai", "budget", target_day.strftime("%Y%m%d"), prefix=cfg.redis_key_prefix)


def is_mock_budget_exceeded(settings: Settings) -> bool:
    return settings.llm_mode == "mock" and settings.llm_mock_scenario == "budget_exceeded"


@dataclass(slots=True)
class BudgetReservation:
    key: str
    day: date
    reserved: int
    settled: bool = False


async def reserve_budget(
    redis: Redis,
    settings: Settings,
    amount: int,
    *,
    day: date | None = None,
    exempt: bool = False,
) -> BudgetReservation | None:
    """Atomically reserve ``amount`` estimated tokens; return ``None`` if daily budget reached.

    ``exempt`` (admin requests) still adds to the total but is never refused by the limit.
    In mock ``budget_exceeded`` scenario, returns ``None`` without touching Redis (D61 §1.7).
    """
    if is_mock_budget_exceeded(settings):
        return None

    target_day = service_date(settings=settings) if day is None else day
    key = ai_budget_key(target_day, settings=settings)
    limit = settings.ai_daily_budget_tokens
    if limit is None or exempt:
        limit = -1
    reserve_amt = max(0, int(amount))

    total = await redis.eval(
        _RESERVE_SCRIPT,
        1,
        key,
        str(limit),
        str(reserve_amt),
        str(AI_BUDGET_TTL_SEC),
    )
    if int(total) < 0:
        return None
    return BudgetReservation(key=key, day=target_day, reserved=reserve_amt)


async def settle_budget(
    redis: Redis,
    reservation: BudgetReservation | None,
    actual_tokens: int,
) -> None:
    """Adjust the reservation to ``actual_tokens`` (idempotent; safe to call once)."""
    if reservation is None or reservation.settled:
        return
    reservation.settled = True
    delta = max(0, int(actual_tokens)) - reservation.reserved
    if delta == 0:
        return
    try:
        await redis.eval(
            _ADJUST_SCRIPT,
            1,
            reservation.key,
            str(delta),
            str(AI_BUDGET_TTL_SEC),
        )
    except Exception as exc:
        logger.warning("ai-proxy budget settle failed (%s)", type(exc).__name__)


async def refund_budget(redis: Redis, reservation: BudgetReservation | None) -> None:
    """Refund the full reservation on pre-answer failure (idempotent)."""
    await settle_budget(redis, reservation, 0)


async def read_budget_used(
    redis: Redis,
    settings: Settings,
    *,
    day: date | None = None,
) -> int:
    key = ai_budget_key(day, settings=settings)
    raw = await redis.get(key)
    return max(0, int(raw)) if raw else 0
