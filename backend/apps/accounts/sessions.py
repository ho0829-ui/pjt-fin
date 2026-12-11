from __future__ import annotations

import hashlib
import secrets
import time
from dataclasses import dataclass
from enum import StrEnum

from django.conf import settings

from apps.common.redis import get_redis, rkey

REUSE_GRACE_SEC = 10.0

# Atomic refresh rotation:
# - presented hash == current secret_hash -> rotate and slide TTL
# - presented hash == prev_secret_hash within REUSE_GRACE_SEC -> grace (issue access only)
# - anything else -> reuse detected, delete session key (caller revokes all user sessions)
_ROTATE_SCRIPT = """
local key = KEYS[1]
if redis.call('EXISTS', key) == 0 then
  return {'missing', ''}
end
local uid = redis.call('HGET', key, 'user_id')
local cur = redis.call('HGET', key, 'secret_hash')
local prev = redis.call('HGET', key, 'prev_secret_hash')
local rotated = tonumber(redis.call('HGET', key, 'rotated_at') or '0')
local presented = ARGV[1]
local now = tonumber(ARGV[2])
local new_hash = ARGV[3]
local grace = tonumber(ARGV[4])
local ttl = tonumber(ARGV[5])
if cur == presented then
  redis.call('HSET', key, 'secret_hash', new_hash, 'prev_secret_hash', cur, 'rotated_at', ARGV[2])
  redis.call('EXPIRE', key, ttl)
  return {'rotated', uid}
end
if prev and prev ~= '' and prev == presented and (now - rotated) <= grace then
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
    new_refresh_token: str | None


def refresh_ttl_sec() -> int:
    return int(getattr(settings, "JWT_REFRESH_TTL_DAYS", 14)) * 24 * 60 * 60


def _secret_digest(secret: str) -> str:
    return hashlib.sha256(secret.encode("utf-8")).hexdigest()


def _to_user_id(raw: str | None) -> int | None:
    return int(raw) if raw and raw.isdigit() else None


def parse_refresh_token(raw: str | None) -> tuple[str, str] | None:
    """Parse opaque '{sid}.{secret}' into (sid, sha256(secret)) or None."""
    if not isinstance(raw, str) or "." not in raw:
        return None
    parts = raw.split(".")
    if len(parts) != 2:
        return None
    sid, secret = parts
    if not sid or not secret or not sid.isalnum() or len(sid) > 64 or len(secret) > 256:
        return None
    return sid, _secret_digest(secret)


def create_session(user_id: int) -> str:
    """Create a Redis refresh session and return opaque '{sid}.{secret}'."""
    sid = secrets.token_hex(16)
    secret = secrets.token_urlsafe(32)
    secret_hash = _secret_digest(secret)
    ttl = refresh_ttl_sec()

    client = get_redis()
    refresh_key = rkey("auth", "refresh", sid)
    sessions_key = rkey("auth", "sessions", user_id)
    pipe = client.pipeline(transaction=True)
    pipe.hset(
        refresh_key,
        mapping={
            "user_id": str(user_id),
            "secret_hash": secret_hash,
            "prev_secret_hash": "",
            "rotated_at": "0",
        },
    )
    pipe.expire(refresh_key, ttl)
    pipe.sadd(sessions_key, sid)
    pipe.expire(sessions_key, ttl)
    pipe.execute()
    return f"{sid}.{secret}"


def rotate_session(raw_token: str | None, *, now_ts: float | None = None) -> RotateResult:
    """Atomically rotate a refresh session; revoke all user sessions on reuse outside grace."""
    parsed = parse_refresh_token(raw_token)
    if parsed is None:
        return RotateResult(outcome=RotateOutcome.MISSING, user_id=None, new_refresh_token=None)

    sid, presented_hash = parsed
    new_secret = secrets.token_urlsafe(32)
    new_hash = _secret_digest(new_secret)
    ttl = refresh_ttl_sec()
    current_ts = time.time() if now_ts is None else now_ts

    client = get_redis()
    outcome_raw, uid_raw = client.eval(
        _ROTATE_SCRIPT,
        1,
        rkey("auth", "refresh", sid),
        presented_hash,
        repr(current_ts),
        new_hash,
        repr(REUSE_GRACE_SEC),
        str(ttl),
    )
    outcome = RotateOutcome(outcome_raw)
    user_id = _to_user_id(uid_raw)

    if outcome is RotateOutcome.ROTATED and user_id is not None:
        client.expire(rkey("auth", "sessions", user_id), ttl)
        return RotateResult(
            outcome=outcome,
            user_id=user_id,
            new_refresh_token=f"{sid}.{new_secret}",
        )

    if outcome is RotateOutcome.GRACE and user_id is not None:
        return RotateResult(outcome=outcome, user_id=user_id, new_refresh_token=None)

    if outcome is RotateOutcome.REUSED and user_id is not None:
        revoke_all_sessions(user_id)
        return RotateResult(outcome=outcome, user_id=user_id, new_refresh_token=None)

    return RotateResult(outcome=RotateOutcome.MISSING, user_id=None, new_refresh_token=None)


def revoke_session_by_token(raw_token: str | None) -> bool:
    """Revoke the session referenced by an opaque refresh token (if it exists)."""
    parsed = parse_refresh_token(raw_token)
    if parsed is None:
        return False
    sid, _ = parsed
    client = get_redis()
    refresh_key = rkey("auth", "refresh", sid)
    stored_uid = _to_user_id(client.hget(refresh_key, "user_id"))
    if stored_uid is None:
        return False
    pipe = client.pipeline(transaction=True)
    pipe.delete(refresh_key)
    pipe.srem(rkey("auth", "sessions", stored_uid), sid)
    pipe.execute()
    return True


def revoke_all_sessions(user_id: int) -> int:
    """Revoke every active refresh session belonging to user_id."""
    client = get_redis()
    sessions_key = rkey("auth", "sessions", user_id)
    sids = client.smembers(sessions_key)
    pipe = client.pipeline(transaction=True)
    for sid in sids:
        pipe.delete(rkey("auth", "refresh", sid))
    pipe.delete(sessions_key)
    pipe.execute()
    return len(sids)
