"""Fixed-window request limits on Redis ``rl:{scope}:{id}`` (03-database.md, 04-api.md §0).

429 ``RATE_LIMITED`` carries ``Retry-After`` and ``X-RateLimit-Remaining: 0``; allowed
requests get ``X-RateLimit-Remaining`` through :func:`ip_rate_limit`.
"""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from fastapi import Request, Response
from redis.asyncio import Redis

from campus_common.client_ip import get_client_ip
from campus_common.config import Settings, get_settings
from campus_common.errors import AppError, ErrorCode
from campus_common.redis import RATE_LIMIT_TTL_SEC, get_redis, rate_limit_key

RATE_LIMIT_REMAINING_HEADER = "X-RateLimit-Remaining"
RATE_LIMIT_MESSAGE = "요청이 너무 많아요. 잠시 후 다시 시도해 주세요."

# INCR, then set the window TTL only when the key is new (or lost its TTL).
_HIT_SCRIPT = """
local count = redis.call('INCR', KEYS[1])
local ttl = redis.call('TTL', KEYS[1])
if ttl < 0 then
  redis.call('EXPIRE', KEYS[1], ARGV[1])
  ttl = tonumber(ARGV[1])
end
return {count, ttl}
"""


@dataclass(frozen=True)
class RateLimitResult:
    limit: int
    count: int
    retry_after_sec: int

    @property
    def allowed(self) -> bool:
        return self.count <= self.limit

    @property
    def remaining(self) -> int:
        return max(0, self.limit - self.count)


async def hit_rate_limit(
    redis: Redis,
    scope: str,
    identifier: str | int,
    limit: int,
    window_sec: int = RATE_LIMIT_TTL_SEC,
) -> RateLimitResult:
    """Count one request in the current window and report whether it is within ``limit``."""
    count, ttl = await redis.eval(
        _HIT_SCRIPT, 1, rate_limit_key(scope, identifier), str(window_sec)
    )
    return RateLimitResult(limit=limit, count=int(count), retry_after_sec=max(1, int(ttl)))


def rate_limited_error(result: RateLimitResult) -> AppError:
    return AppError(
        ErrorCode.RATE_LIMITED,
        429,
        RATE_LIMIT_MESSAGE,
        details={"retry_after_sec": result.retry_after_sec},
        headers={
            "Retry-After": str(result.retry_after_sec),
            RATE_LIMIT_REMAINING_HEADER: "0",
        },
    )


async def enforce_rate_limit(
    redis: Redis,
    scope: str,
    identifier: str | int,
    limit: int,
    window_sec: int = RATE_LIMIT_TTL_SEC,
) -> RateLimitResult | None:
    """Raise 429 ``RATE_LIMITED`` once ``limit`` is exceeded. ``limit <= 0`` disables it."""
    if limit <= 0:
        return None
    result = await hit_rate_limit(redis, scope, identifier, limit, window_sec)
    if not result.allowed:
        raise rate_limited_error(result)
    return result


LimitSource = int | Callable[[Settings], int]


def ip_rate_limit(
    scope: str,
    limit: LimitSource,
    *,
    window_sec: int = RATE_LIMIT_TTL_SEC,
) -> Callable[[Request, Response], Awaitable[None]]:
    """FastAPI dependency: per-client-IP limit for one scope (``rl:{scope}:{ip}``).

    ``limit`` may read settings at request time (e.g. ``lambda s: s.guest_rate_limit_per_min``).
    """

    async def dependency(request: Request, response: Response) -> None:
        resolved = limit(get_settings()) if callable(limit) else limit
        result = await enforce_rate_limit(
            get_redis(), scope, get_client_ip(request), resolved, window_sec
        )
        if result is not None:
            response.headers[RATE_LIMIT_REMAINING_HEADER] = str(result.remaining)

    return dependency
