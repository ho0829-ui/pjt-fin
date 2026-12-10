"""Redis async client and key/TTL helpers matching docs/spec/03-database.md and 04-api.md §4."""

import hashlib
from datetime import date, datetime

from redis.asyncio import Redis

from campus_common.config import get_settings
from campus_common.time import service_date

# TTL constants (seconds) from docs/spec/03-database.md
AUTH_REFRESH_TTL_SEC = 14 * 24 * 60 * 60
AUTH_VERIFY_TTL_SEC = 24 * 60 * 60
AUTH_RESET_TTL_SEC = 30 * 60
AUTH_FAIL_TTL_SEC = 15 * 60
AUTH_OAUTH_TTL_SEC = 10 * 60
GUEST_TTL_SEC = 3 * 60 * 60
RATE_LIMIT_TTL_SEC = 60
AI_BUDGET_TTL_SEC = 2 * 24 * 60 * 60
AI_USAGE_TTL_SEC = 2 * 24 * 60 * 60
GB_EVENT_TTL_SEC = 24 * 60 * 60
GB_TICKET_TTL_SEC = 30
GB_ONLINE_TTL_SEC = 10
PRESENCE_INST_TTL_SEC = 10

# Fixed Redis keys and stream names (03-database.md & 04-api.md §4)
PRESENCE_INSTANCES_KEY = "presence:instances"
STREAM_EVENTS_ATTEMPT = "events:attempt"
STREAM_EVENTS_CONTENT = "events:content"
STREAM_EVENTS_VIEWS = "events:views"

_redis_client: Redis | None = None
_redis_url: str | None = None


def get_redis() -> Redis:
    """Return the cached async Redis client for the configured REDIS_URL.

    Refuses URL changes while a client is still cached so connections are never
    leaked; call ``await close_redis()`` before switching ``REDIS_URL``.
    """
    global _redis_client, _redis_url
    url = get_settings().redis_url.get_secret_value()
    if _redis_client is not None:
        if _redis_url != url:
            raise RuntimeError(
                "REDIS_URL changed while a Redis client is still active; "
                "call close_redis() before switching URLs."
            )
        return _redis_client
    _redis_client = Redis.from_url(url, decode_responses=True)
    _redis_url = url
    return _redis_client


async def close_redis() -> None:
    """Close and clear the cached async Redis client."""
    global _redis_client, _redis_url
    if _redis_client is not None:
        await _redis_client.aclose()
    _redis_client = None
    _redis_url = None


def _format_service_day(day: date | datetime | None = None) -> str:
    if day is None:
        resolved = service_date()
    elif isinstance(day, datetime):
        resolved = service_date(day)
    else:
        resolved = day
    return resolved.strftime("%Y%m%d")


# Auth & guest keys
def token_digest(token: str) -> str:
    """SHA-256 hex of a one-time token, so a Redis dump never yields a usable link."""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def auth_refresh_key(sid: str) -> str:
    """Refresh session (one per login) Hash: user_id, jti, prev_jti, rotated_at."""
    return f"auth:refresh:{sid}"


def auth_sessions_key(user_id: int | str) -> str:
    """Set of a user's refresh session IDs (revoke all on password reset / account deletion)."""
    return f"auth:sessions:{user_id}"


def auth_verify_key(token: str) -> str:
    """Email verification key; the raw token is hashed (only the digest is stored)."""
    return f"auth:verify:{token_digest(token)}"


def auth_reset_key(token: str) -> str:
    """Password reset key; the raw token is hashed (only the digest is stored)."""
    return f"auth:reset:{token_digest(token)}"


def auth_oauth_key(state: str) -> str:
    """Google OAuth state -> PKCE code_verifier (one-time, GETDEL)."""
    return f"auth:oauth:{state}"


def auth_fail_key(email: str) -> str:
    return f"auth:fail:{email.strip().lower()}"


def guest_key(token: str) -> str:
    return f"guest:{token}"


# Rate limit & cache keys
def rate_limit_key(scope: str, identifier: str | int) -> str:
    return f"rl:{scope}:{identifier}"


def cache_key(domain: str, identifier: str) -> str:
    return f"cache:{domain}:{identifier}"


# AI daily budget / usage keys (KST service_date YYYYMMDD)
def ai_budget_key(day: date | datetime | None = None) -> str:
    return f"ai:budget:{_format_service_day(day)}"


def ai_usage_key(user_id: int | str, day: date | datetime | None = None) -> str:
    return f"ai:usage:{user_id}:{_format_service_day(day)}"


# Golden Bell keys & Pub/Sub / Stream
def gb_state_key(event_id: int) -> str:
    return f"gb:{event_id}:state"


def gb_alive_key(event_id: int) -> str:
    return f"gb:{event_id}:alive"


def gb_answered_key(event_id: int, seq: int) -> str:
    return f"gb:{event_id}:answered:{seq}"


def gb_correct_key(event_id: int, seq: int) -> str:
    return f"gb:{event_id}:correct:{seq}"


def gb_dist_key(event_id: int, seq: int) -> str:
    return f"gb:{event_id}:dist:{seq}"


def gb_board_key(event_id: int) -> str:
    return f"gb:{event_id}:board"


def gb_answers_stream(event_id: int) -> str:
    return f"gb:{event_id}:answers"


def gb_broadcast_channel(event_id: int) -> str:
    return f"gb:{event_id}:broadcast"


def gb_ticket_key(ticket: str) -> str:
    return f"gb:ticket:{ticket}"


def gb_online_key(event_id: int, instance: str) -> str:
    return f"gb:{event_id}:online:{instance}"


# Presence & views keys
def presence_inst_key(instance: str) -> str:
    return f"presence:inst:{instance}"


def views_post_key(post_id: int) -> str:
    return f"views:post:{post_id}"


# Dead-letter queue stream helper (04-api.md §4)
def dlq_stream(stream_name: str) -> str:
    return f"dlq:{stream_name}"
