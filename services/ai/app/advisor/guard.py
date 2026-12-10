"""Per-user daily advisor runs: ``advisor:runs:{user}:{YYYYMMDD KST}`` (03-database.md Redis,
``ADVISOR_USER_DAILY_RUNS``, D44(10)).

Only the assignment stage of ``trigger=attempt`` takes a run (D45 H6): the review update
costs no LLM tokens and always happens. A run that ends in a transient failure (503) or is
refused by the global budget is given back. The global budget itself is the TA's
``ai:budget:{date}`` with the same reserve/settle functions (``app.guard.quota``).
"""

from __future__ import annotations

from datetime import date

from redis.asyncio import Redis

ADVISOR_RUNS_TTL_SEC = 2 * 24 * 60 * 60

# INCR; when that passes the limit, undo it. Returns 1 (taken) / 0 (refused).
_TAKE_SCRIPT = """
local count = redis.call('INCR', KEYS[1])
if redis.call('TTL', KEYS[1]) < 0 then
  redis.call('EXPIRE', KEYS[1], ARGV[2])
end
if count > tonumber(ARGV[1]) then
  redis.call('DECR', KEYS[1])
  return 0
end
return 1
"""

# DECR but never below zero.
_REFUND_SCRIPT = """
local count = tonumber(redis.call('GET', KEYS[1]) or '0')
if count > 0 then
  return redis.call('DECR', KEYS[1])
end
return count
"""


def advisor_runs_key(user_id: int, day: date) -> str:
    return f"advisor:runs:{user_id}:{day.strftime('%Y%m%d')}"


async def take_daily_run(redis: Redis, user_id: int, limit: int, day: date) -> bool:
    if limit <= 0:
        return False
    taken = await redis.eval(
        _TAKE_SCRIPT, 1, advisor_runs_key(user_id, day), str(limit), str(ADVISOR_RUNS_TTL_SEC)
    )
    return bool(int(taken))


async def refund_daily_run(redis: Redis, user_id: int, day: date) -> None:
    await redis.eval(_REFUND_SCRIPT, 1, advisor_runs_key(user_id, day))


async def daily_runs(redis: Redis, user_id: int, day: date) -> int:
    value = await redis.get(advisor_runs_key(user_id, day))
    return int(value) if value else 0
