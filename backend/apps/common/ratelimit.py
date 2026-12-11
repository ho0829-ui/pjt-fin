from __future__ import annotations

import hashlib
from dataclasses import dataclass
from typing import Any

from apps.common.client_ip import get_client_ip
from apps.common.exceptions import RateLimited
from apps.common.redis import get_redis, rkey

RATE_LIMIT_WINDOW_SEC = 60
RATE_LIMIT_REMAINING_HEADER = "X-RateLimit-Remaining"

# Fixed-window atomic hit: INCR, then set TTL only when the key is new or missing TTL.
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


def email_rate_limit_id(email: str) -> str:
    """Hash email (first 32 hex chars of SHA-256) so raw addresses never enter Redis keys."""
    return hashlib.sha256(email.strip().lower().encode("utf-8")).hexdigest()[:32]


def hit_rate_limit(
    scope: str,
    identifier: str | int,
    limit: int,
    *,
    window_sec: int = RATE_LIMIT_WINDOW_SEC,
) -> RateLimitResult:
    """Increment the fixed-window counter under rkey('rl', scope, identifier)."""
    client = get_redis()
    count, ttl = client.eval(
        _HIT_SCRIPT,
        1,
        rkey("rl", scope, identifier),
        str(window_sec),
    )
    return RateLimitResult(
        limit=limit,
        count=int(count),
        retry_after_sec=max(1, int(ttl)),
    )


def enforce_rate_limit(
    scope: str,
    identifier: str | int,
    limit: int,
    *,
    window_sec: int = RATE_LIMIT_WINDOW_SEC,
) -> RateLimitResult | None:
    """Enforce a fixed-window limit; limit <= 0 disables rate limiting."""
    if limit <= 0:
        return None
    result = hit_rate_limit(scope, identifier, limit, window_sec=window_sec)
    if not result.allowed:
        raise RateLimited(
            retry_after=result.retry_after_sec,
            details={"retry_after_sec": result.retry_after_sec},
        )
    return result


def enforce_ip_rate_limit(
    request: Any,
    scope: str,
    limit: int,
    *,
    window_sec: int = RATE_LIMIT_WINDOW_SEC,
) -> RateLimitResult | None:
    """Enforce a per-client-IP fixed-window limit."""
    return enforce_rate_limit(scope, get_client_ip(request), limit, window_sec=window_sec)


def attach_rate_limit_header(response: Any, result: RateLimitResult | None) -> Any:
    if result is not None:
        response[RATE_LIMIT_REMAINING_HEADER] = str(result.remaining)
    return response
