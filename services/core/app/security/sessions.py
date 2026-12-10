"""Refresh sessions in Redis (rotation + reuse detection).

- ``auth:refresh:{sid}`` Hash ``{user_id, jti, prev_jti, rotated_at}``, sliding TTL
  (``JWT_REFRESH_TTL_DAYS``). One per login.
- ``auth:sessions:{user_id}`` Set of sids, to revoke every session at once.

Rotation is a single Lua script so two concurrent refreshes cannot both rotate:
- presented jti == current     -> rotate to a new jti
- presented jti == previous and rotated within ``REUSE_GRACE_SEC`` -> grace (two tabs
  refreshing at once: issue an access token only, the cookie is already updated)
- anything else                -> reuse detected, the whole session is deleted
"""

import time
from dataclasses import dataclass
from enum import StrEnum

from redis.asyncio import Redis

from app.security.tokens import new_token_id, refresh_ttl_sec
from campus_common.redis import auth_refresh_key, auth_sessions_key

REUSE_GRACE_SEC = 10.0

_ROTATE_SCRIPT = """
local key = KEYS[1]
if redis.call('EXISTS', key) == 0 then
  return {'missing', ''}
end
local uid = redis.call('HGET', key, 'user_id')
local cur = redis.call('HGET', key, 'jti')
local prev = redis.call('HGET', key, 'prev_jti')
local rotated = tonumber(redis.call('HGET', key, 'rotated_at') or '0')
local now = tonumber(ARGV[2])
if cur == ARGV[1] then
  redis.call('HSET', key, 'jti', ARGV[3], 'prev_jti', cur, 'rotated_at', ARGV[2])
  redis.call('EXPIRE', key, tonumber(ARGV[5]))
  return {'rotated', uid}
end
if prev and prev == ARGV[1] and (now - rotated) <= tonumber(ARGV[4]) then
  return {'grace', uid}
end
redis.call('DEL', key)
return {'reused', uid}
"""


class RotateOutcome(StrEnum):
    ROTATED = "rotated"
    GRACE = "grace"
    REUSED = "reused"
    MISSING = "missing"


@dataclass(frozen=True)
class RotateResult:
    outcome: RotateOutcome
    user_id: int | None
    new_jti: str | None


def _to_user_id(raw: str | None) -> int | None:
    return int(raw) if raw and raw.isdigit() else None


async def create_session(redis: Redis, user_id: int) -> tuple[str, str]:
    """Create a refresh session; return ``(sid, jti)``."""
    sid, jti = new_token_id(), new_token_id()
    ttl = refresh_ttl_sec()
    async with redis.pipeline(transaction=True) as pipe:
        pipe.hset(
            auth_refresh_key(sid),
            mapping={"user_id": str(user_id), "jti": jti, "prev_jti": "", "rotated_at": "0"},
        )
        pipe.expire(auth_refresh_key(sid), ttl)
        pipe.sadd(auth_sessions_key(user_id), sid)
        pipe.expire(auth_sessions_key(user_id), ttl)
        await pipe.execute()
    return sid, jti


async def rotate_session(redis: Redis, sid: str, jti: str) -> RotateResult:
    new_jti = new_token_id()
    ttl = refresh_ttl_sec()
    outcome_raw, uid_raw = await redis.eval(
        _ROTATE_SCRIPT,
        1,
        auth_refresh_key(sid),
        jti,
        repr(time.time()),
        new_jti,
        repr(REUSE_GRACE_SEC),
        str(ttl),
    )
    outcome = RotateOutcome(outcome_raw)
    user_id = _to_user_id(uid_raw)
    if outcome is RotateOutcome.ROTATED and user_id is not None:
        await redis.expire(auth_sessions_key(user_id), ttl)
    elif outcome is RotateOutcome.REUSED and user_id is not None:
        await redis.srem(auth_sessions_key(user_id), sid)
    return RotateResult(
        outcome=outcome,
        user_id=user_id,
        new_jti=new_jti if outcome is RotateOutcome.ROTATED else None,
    )


async def revoke_session(redis: Redis, sid: str, *, owner_id: int | None = None) -> bool:
    """Delete one session. With ``owner_id``, only when it belongs to that user."""
    key = auth_refresh_key(sid)
    stored = _to_user_id(await redis.hget(key, "user_id"))
    if stored is None or (owner_id is not None and stored != owner_id):
        return False
    async with redis.pipeline(transaction=True) as pipe:
        pipe.delete(key)
        pipe.srem(auth_sessions_key(stored), sid)
        await pipe.execute()
    return True


async def revoke_all_sessions(redis: Redis, user_id: int) -> int:
    """Delete every refresh session of the user (password reset, account deletion)."""
    sids = await redis.smembers(auth_sessions_key(user_id))
    async with redis.pipeline(transaction=True) as pipe:
        for sid in sids:
            pipe.delete(auth_refresh_key(sid))
        pipe.delete(auth_sessions_key(user_id))
        await pipe.execute()
    return len(sids)
