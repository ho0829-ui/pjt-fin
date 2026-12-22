from __future__ import annotations

import hashlib
import secrets
from dataclasses import dataclass
from enum import StrEnum

from django.conf import settings

from apps.common.redis import get_redis, rkey

REUSE_GRACE_SEC = 10.0
MAX_PREV_HASHES = 3

# Atomic refresh rotation using Redis server TIME (L2, L10):
# - presented == secret_hash -> rotate, slide TTL, keep up to N=3 recent superseded hashes
# - presented == prev_secret_hash within REUSE_GRACE_SEC -> grace (issue access only)
# - presented matches any superseded hash in prev_hashes -> reuse detected, delete session key
# - anything else (unrelated/forged secret) -> missing (401, victim's sessions stay intact)
_ROTATE_SCRIPT = """
local key = KEYS[1]
if redis.call('EXISTS', key) == 0 then
  return {'missing', ''}
end
local t = redis.call('TIME')
local now = tonumber(t[1]) + tonumber(t[2]) / 1000000.0
local uid = redis.call('HGET', key, 'user_id')
local cur = redis.call('HGET', key, 'secret_hash')
local prev = redis.call('HGET', key, 'prev_secret_hash') or ''
local prev_hashes = redis.call('HGET', key, 'prev_hashes') or ''
local rotated = tonumber(redis.call('HGET', key, 'rotated_at') or '0')
local presented = ARGV[1]
local new_hash = ARGV[2]
local grace = tonumber(ARGV[3])
local ttl = tonumber(ARGV[4])
local max_prev = tonumber(ARGV[5])

if cur == presented then
  local list = {cur}
  for h in string.gmatch(prev_hashes, '[^,]+') do
    if #list >= max_prev then
      break
    end
    if h ~= cur then
      table.insert(list, h)
    end
  end
  local updated_prev = table.concat(list, ',')
  redis.call(
    'HSET', key,
    'secret_hash', new_hash,
    'prev_secret_hash', cur,
    'prev_hashes', updated_prev,
    'rotated_at', string.format('%.6f', now)
  )
  redis.call('EXPIRE', key, ttl)
  return {'rotated', uid}
end

if prev ~= '' and prev == presented and (now - rotated) <= grace then
  return {'grace', uid}
end

for h in string.gmatch(prev_hashes, '[^,]+') do
  if h == presented then
    redis.call('DEL', key)
    return {'reused', uid}
  end
end

return {'missing', ''}
"""

# Atomic secret-verified revocation for logout/re-login (L2):
# Revokes only when the presented secret is the current one or a superseded one still kept in
# prev_hashes, regardless of REUSE_GRACE_SEC. A client whose rotated cookie is still in flight logs
# out with the old secret; ignoring it would leave the session alive for the late cookie to restore.
# Replaying such a secret on refresh already revokes every session, so this grants nothing new.
# Unrelated/forged secrets never match.
_REVOKE_IF_MATCH_SCRIPT = """
local key = KEYS[1]
if redis.call('EXISTS', key) == 0 then
  return ''
end
local uid = redis.call('HGET', key, 'user_id') or ''
local cur = redis.call('HGET', key, 'secret_hash') or ''
local prev = redis.call('HGET', key, 'prev_secret_hash') or ''
local prev_hashes = redis.call('HGET', key, 'prev_hashes') or ''
local presented = ARGV[1]

local matched = cur == presented or (prev ~= '' and prev == presented)
if not matched then
  for h in string.gmatch(prev_hashes, '[^,]+') do
    if h == presented then
      matched = true
      break
    end
  end
end

if matched then
  redis.call('DEL', key)
  return uid
end
return ''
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


def _prune_expired_sessions(user_id: int) -> int:
    """Remove expired sid entries from auth:sessions:{user_id} (L9)."""
    client = get_redis()
    sessions_key = rkey("auth", "sessions", user_id)
    sids = list(client.smembers(sessions_key))
    if not sids:
        return 0
    pipe = client.pipeline(transaction=False)
    for sid in sids:
        pipe.exists(rkey("auth", "refresh", sid))
    exists_flags = pipe.execute()
    stale = [sid for sid, alive in zip(sids, exists_flags, strict=True) if not alive]
    if stale:
        client.srem(sessions_key, *stale)
    return len(stale)


def create_session(user_id: int) -> str:
    """Create a Redis refresh session and return opaque '{sid}.{secret}'."""
    sid = secrets.token_hex(16)
    secret = secrets.token_urlsafe(32)
    secret_hash = _secret_digest(secret)
    ttl = refresh_ttl_sec()

    client = get_redis()
    _prune_expired_sessions(user_id)
    refresh_key = rkey("auth", "refresh", sid)
    sessions_key = rkey("auth", "sessions", user_id)
    pipe = client.pipeline(transaction=True)
    pipe.hset(
        refresh_key,
        mapping={
            "user_id": str(user_id),
            "secret_hash": secret_hash,
            "prev_secret_hash": "",
            "prev_hashes": "",
            "rotated_at": "0",
        },
    )
    pipe.expire(refresh_key, ttl)
    pipe.sadd(sessions_key, sid)
    pipe.expire(sessions_key, ttl)
    pipe.execute()
    return f"{sid}.{secret}"


def rotate_session(raw_token: str | None) -> RotateResult:
    """Atomically rotate a refresh session using Redis TIME; revoke all on true reuse."""
    parsed = parse_refresh_token(raw_token)
    if parsed is None:
        return RotateResult(outcome=RotateOutcome.MISSING, user_id=None, new_refresh_token=None)

    sid, presented_hash = parsed
    new_secret = secrets.token_urlsafe(32)
    new_hash = _secret_digest(new_secret)
    ttl = refresh_ttl_sec()

    client = get_redis()
    outcome_raw, uid_raw = client.eval(
        _ROTATE_SCRIPT,
        1,
        rkey("auth", "refresh", sid),
        presented_hash,
        new_hash,
        repr(REUSE_GRACE_SEC),
        str(ttl),
        str(MAX_PREV_HASHES),
    )
    outcome = RotateOutcome(outcome_raw)
    user_id = _to_user_id(uid_raw)

    if outcome is RotateOutcome.ROTATED and user_id is not None:
        _prune_expired_sessions(user_id)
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
    """Revoke the token's session if its secret is the current or a recently rotated one (L2)."""
    parsed = parse_refresh_token(raw_token)
    if parsed is None:
        return False
    sid, presented_hash = parsed
    client = get_redis()
    uid_raw = client.eval(
        _REVOKE_IF_MATCH_SCRIPT,
        1,
        rkey("auth", "refresh", sid),
        presented_hash,
    )
    stored_uid = _to_user_id(uid_raw)
    if stored_uid is None:
        return False
    client.srem(rkey("auth", "sessions", stored_uid), sid)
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
