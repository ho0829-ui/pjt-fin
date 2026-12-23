"""Django-side AI rate limit, per-user daily quota, and read-only global budget check (D52, D61).

Key ownership (06-ai.md §4):
  - ``rl:ai_chat:{user_id}``: per-user RPM fixed window (Django owns)
  - ``ai:usage:{user_id}:{YYYYMMDD KST}``: per-user daily question counter (Django owns, TTL 2d)
  - ``ai:budget:{YYYYMMDD KST}``: global daily token budget (ai-proxy owns; Django READS ONLY)
"""

from __future__ import annotations

from datetime import date
from typing import Any

from django.conf import settings

from apps.accounts.models import User, UserRole
from apps.common.ratelimit import RateLimitResult, enforce_rate_limit
from apps.common.redis import get_redis, rkey
from apps.common.time import service_date

AI_CHAT_RPM_SCOPE = "ai_chat"
AI_USAGE_TTL_SEC = 2 * 24 * 60 * 60  # 2 days (03-database.md)

# Atomic take: INCR; set 2-day TTL if new; undo and refuse if count > limit.
# A negative limit counts the question but never refuses it (admins).
_TAKE_DAILY_SCRIPT = """
local count = redis.call('INCR', KEYS[1])
if redis.call('TTL', KEYS[1]) < 0 then
  redis.call('EXPIRE', KEYS[1], ARGV[2])
end
local limit = tonumber(ARGV[1])
if limit >= 0 and count > limit then
  count = redis.call('DECR', KEYS[1])
  return {0, count}
end
return {1, count}
"""

# Atomic refund: DECR clamped at 0.
_REFUND_DAILY_SCRIPT = """
local count = tonumber(redis.call('GET', KEYS[1]) or '0')
if count > 0 then
  return redis.call('DECR', KEYS[1])
end
return count
"""


def has_unlimited_ai(user: Any) -> bool:
    """Only an active ``role=admin`` user is exempt from the daily AI limits (06-ai.md §4).

    The single place that decides it, for the TA and the advisor. Callers pass a user just read
    from the DB, so a role change applies from the next request. RPM still applies to admins.
    """
    return (
        isinstance(user, User)
        and user.is_active
        and user.deleted_at is None
        and user.role == UserRole.ADMIN
    )


def ai_usage_key(user_id: int, day: date | None = None) -> str:
    target_day = service_date() if day is None else day
    return rkey("ai", "usage", user_id, target_day.strftime("%Y%m%d"))


def ai_budget_key(day: date | None = None) -> str:
    target_day = service_date() if day is None else day
    return rkey("ai", "budget", target_day.strftime("%Y%m%d"))


def enforce_ai_rpm(user_id: int, *, limit: int | None = None) -> RateLimitResult | None:
    """Enforce per-user RPM limit on ``rl:ai_chat:{user_id}``; limit <= 0 disables it."""
    resolved_limit = int(settings.AI_USER_RPM) if limit is None else int(limit)
    return enforce_rate_limit(AI_CHAT_RPM_SCOPE, user_id, resolved_limit)


def take_daily_question(
    user_id: int,
    *,
    limit: int | None = None,
    day: date | None = None,
    unlimited: bool = False,
) -> date | None:
    """Atomically reserve 1 daily question slot (``unlimited`` still counts, never refuses).

    Returns the KST service date the slot was taken on, or ``None`` when the limit is 0 or
    exhausted. Pass that date to ``refund_daily_question(user_id, day=...)`` so a refund after
    midnight still restores the right day's counter (N4).
    """
    resolved_limit = int(settings.AI_USER_DAILY_LIMIT) if limit is None else int(limit)
    if unlimited:
        resolved_limit = -1
    elif resolved_limit <= 0:
        return None
    target_day = service_date() if day is None else day
    allowed, _count = get_redis().eval(
        _TAKE_DAILY_SCRIPT,
        1,
        ai_usage_key(user_id, day=target_day),
        str(resolved_limit),
        str(AI_USAGE_TTL_SEC),
    )
    return target_day if int(allowed) else None


def refund_daily_question(user_id: int, *, day: date | None = None) -> int:
    """Refund 1 daily question slot (clamped at 0) when upstream proxy/LLM fails.

    Pass the date returned by ``take_daily_question``; ``None`` means today (KST).
    """
    remaining = get_redis().eval(
        _REFUND_DAILY_SCRIPT,
        1,
        ai_usage_key(user_id, day=day),
    )
    return max(0, int(remaining))


def used_today(user_id: int, *, day: date | None = None) -> int:
    """Return how many AI questions ``user_id`` used on the KST service date."""
    raw = get_redis().get(ai_usage_key(user_id, day=day))
    return max(0, int(raw)) if raw else 0


def is_budget_exceeded(*, day: date | None = None, exempt: bool = False) -> bool:
    """Read-only check of whether global daily AI token budget is exhausted (P-4).

    ``exempt`` ignores the real budget. The mock ``budget_exceeded`` scenario still applies to
    everyone, as in ai-proxy, because it exists to show that screen.
    Never writes to ``ai:budget:{date}`` (owned by ``ai-proxy``).
    """
    if settings.LLM_MODE == "mock" and settings.LLM_MOCK_SCENARIO == "budget_exceeded":
        return True
    if exempt:
        return False
    limit = getattr(settings, "AI_DAILY_BUDGET_TOKENS", None)
    if limit is None or int(limit) <= 0:
        return False
    raw = get_redis().get(ai_budget_key(day=day))
    used = max(0, int(raw)) if raw else 0
    return used >= int(limit)


def get_ai_usage_summary(
    user_id: int,
    *,
    day: date | None = None,
    unlimited: bool = False,
) -> dict[str, Any]:
    """Assemble payload for ``GET /api/v1/me/ai-usage``.

    For an unlimited user ``remaining`` never runs down, so a client that only knows
    ``remaining`` does not lock the chat. ``budget_exceeded`` stays the service-wide fact.
    """
    used = used_today(user_id, day=day)
    daily_limit = max(0, int(settings.AI_USER_DAILY_LIMIT))
    return {
        "used_today": used,
        "daily_limit": daily_limit,
        "remaining": max(1, daily_limit) if unlimited else max(0, daily_limit - used),
        "unlimited": unlimited,
        "ai_mode": str(settings.LLM_MODE),
        "budget_exceeded": is_budget_exceeded(day=day),
    }
