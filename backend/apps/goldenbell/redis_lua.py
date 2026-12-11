from __future__ import annotations

import contextlib
import json
import uuid
import weakref
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum
from typing import Any

from apps.common.redis import rkey

# --- constants ------------------------------------------------------------------------------

SCORE_UNIT = 10_000_000  # board points per correct answer (D44, D45)
MAX_LATENCY_MS = SCORE_UNIT - 1
EVENT_TTL_SEC = 24 * 60 * 60  # 1 day after finalization (D51)
INSTANCE_WINDOW_MS = 10_000  # per-server aggregation window (D34, D59)
STATS_TTL_MS = INSTANCE_WINDOW_MS
JOIN_RATE_SCOPE = "gb_join"
JOIN_RATE_PER_MIN = 30  # per user / guest (D44)
QUESTION_KINDS = ("choice", "predict", "ox")
OX_CHOICES = ("O", "X")


class Phase(StrEnum):
    WAITING = "waiting"
    QUESTION = "question"
    CLOSED = "closed"  # computed: phase=question and now > deadline_ts (never stored)
    REVEAL = "reveal"
    ENDED = "ended"


class Role(StrEnum):
    PLAYER = "player"
    HOST = "host"


class BroadcastKind(StrEnum):
    STATE = "state"
    QUESTION = "question"
    REVEAL = "reveal"
    ENDED = "ended"


# --- keys (ALL constructed via rkey()) ------------------------------------------------------


@dataclass(frozen=True)
class GbKeys:
    """Every Redis key for one Golden Bell event (03-database.md + D51 + D59)."""

    event_id: int

    @property
    def state(self) -> str:
        return rkey("gb", self.event_id, "state")

    @property
    def answer_key(self) -> str:
        return rkey("gb", self.event_id, "answer_key")

    @property
    def alive(self) -> str:
        return rkey("gb", self.event_id, "alive")

    @property
    def board(self) -> str:
        return rkey("gb", self.event_id, "board")

    @property
    def eliminated(self) -> str:
        return rkey("gb", self.event_id, "eliminated")

    @property
    def nick(self) -> str:
        return rkey("gb", self.event_id, "nick")

    @property
    def instances(self) -> str:
        return rkey("gb", self.event_id, "instances")

    def answered(self, seq: int) -> str:
        return rkey("gb", self.event_id, "answered", seq)

    def ans(self, seq: int) -> str:
        return rkey("gb", self.event_id, "ans", seq)

    def correct(self, seq: int) -> str:
        return rkey("gb", self.event_id, "correct", seq)

    def dist(self, seq: int) -> str:
        return rkey("gb", self.event_id, "dist", seq)

    def stats(self, instance: str) -> str:
        return rkey("gb", self.event_id, "stats", instance)

    def fixed_keys(self) -> list[str]:
        return [
            self.state,
            self.answer_key,
            self.alive,
            self.board,
            self.eliminated,
            self.nick,
            self.instances,
        ]

    def per_seq_keys(self, seq: int) -> list[str]:
        return [
            self.answered(seq),
            self.ans(seq),
            self.correct(seq),
            self.dist(seq),
        ]

    def expiring_keys(self, question_count: int) -> list[str]:
        keys = self.fixed_keys()
        for seq in range(1, question_count + 1):
            keys.extend(self.per_seq_keys(seq))
        return keys


def ticket_key(ticket: str) -> str:
    return rkey("gb", "ticket", ticket)


def group_name(event_id: int) -> str:
    """Channels group name for cross-instance Golden Bell signals (D59, no colons)."""
    return f"gb.{event_id}"


def join_rate_identifier(*, user_id: int | None = None, guest_id: str | None = None) -> str:
    if user_id is not None:
        return f"u:{user_id}"
    if guest_id is not None:
        return f"g:{guest_id}"
    raise ValueError("user_id or guest_id is required")


# --- JSON / state / ticket helpers ----------------------------------------------------------


def dump_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def _int_or_none(raw: str | None) -> int | None:
    if raw is None or raw == "":
        return None
    return int(raw)


def _json_or_none(raw: str | None) -> Any:
    if raw is None or raw == "":
        return None
    return json.loads(raw)


def _is_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _to_int(raw: str | None) -> int:
    try:
        return int(float(raw)) if raw is not None else 0
    except ValueError:
        return 0


@dataclass(frozen=True)
class GbState:
    """``gb:{id}:state`` Hash representation (``closed`` is computed, never stored)."""

    phase: str
    seq: int = 0
    question_count: int = 0
    time_limit_ms: int = 0
    grace_ms: int = 0
    opened_ts: int | None = None
    deadline_ts: int | None = None
    choice_count: int = 0
    starts_at: int | None = None
    question: dict[str, Any] | None = None
    reveal: dict[str, Any] | None = None

    @classmethod
    def from_hash(cls, data: Mapping[str, str]) -> GbState | None:
        if not data or not data.get("phase"):
            return None
        return cls(
            phase=data["phase"],
            seq=int(data.get("seq") or 0),
            question_count=int(data.get("question_count") or 0),
            time_limit_ms=int(data.get("time_limit_ms") or 0),
            grace_ms=int(data.get("grace_ms") or 0),
            opened_ts=_int_or_none(data.get("opened_ts")),
            deadline_ts=_int_or_none(data.get("deadline_ts")),
            choice_count=int(data.get("choice_count") or 0),
            starts_at=_int_or_none(data.get("starts_at")),
            question=_json_or_none(data.get("question")),
            reveal=_json_or_none(data.get("reveal")),
        )

    def phase_at(self, now_ms: int) -> str:
        if (
            self.phase == Phase.QUESTION
            and self.deadline_ts is not None
            and now_ms > self.deadline_ts
        ):
            return Phase.CLOSED
        return self.phase

    @property
    def visible_deadline_ts(self) -> int | None:
        if self.phase in (Phase.WAITING, Phase.ENDED):
            return None
        return self.deadline_ts


@dataclass(frozen=True)
class GbTicket:
    """``gb:ticket:{ticket}`` payload: ``{event_id, participant_id, role}``."""

    event_id: int
    participant_id: int | None
    role: str

    def encode(self) -> str:
        return dump_json(
            {
                "event_id": self.event_id,
                "participant_id": self.participant_id,
                "role": self.role,
            }
        )

    @classmethod
    def decode(cls, raw: str) -> GbTicket:
        data = json.loads(raw)
        if not isinstance(data, dict):
            raise ValueError("ticket is not an object")
        event_id = data.get("event_id")
        participant_id = data.get("participant_id")
        role = data.get("role")
        if not _is_int(event_id) or role not in (Role.PLAYER, Role.HOST):
            raise ValueError("malformed ticket")
        if role == Role.PLAYER and not _is_int(participant_id):
            raise ValueError("player ticket without participant_id")
        if role == Role.HOST and participant_id is not None:
            raise ValueError("host ticket with participant_id")
        return cls(event_id=event_id, participant_id=participant_id, role=role)


def canonical_answer_id(raw: Any) -> str | None:
    if not isinstance(raw, str) or not (32 <= len(raw) <= 36):
        return None
    try:
        return str(uuid.UUID(raw))
    except ValueError:
        return None


# --- score / rank / question helpers --------------------------------------------------------


def board_points(latency_ms: int) -> int:
    return SCORE_UNIT - min(max(0, latency_ms), MAX_LATENCY_MS)


def decode_board_score(z: float | int | None) -> tuple[int, int]:
    """Decode board score z -> (correct_count, total_latency_ms) (D45)."""
    if z is None:
        return 0, 0
    value = round(float(z))
    if value <= 0:
        return 0, 0
    score = (value + SCORE_UNIT - 1) // SCORE_UNIT
    return score, score * SCORE_UNIT - value


def competition_ranks(scores: Iterable[tuple[Any, float | int | None]]) -> dict[Any, int]:
    """Competition ranks (1, 2, 2, 4): higher z first; equal z share rank."""
    ordered = sorted(
        ((key, round(float(z or 0))) for key, z in scores),
        key=lambda item: -item[1],
    )
    ranks: dict[Any, int] = {}
    previous: int | None = None
    rank = 0
    for index, (key, z) in enumerate(ordered, start=1):
        if z != previous:
            rank = index
            previous = z
        ranks[key] = rank
    return ranks


def question_choices(kind: str, choices: Sequence[str] | None) -> list[str]:
    if kind == "ox":
        return list(OX_CHOICES)
    if not choices:
        raise ValueError("choice/predict question without choices")
    return [str(choice) for choice in choices]


def answer_index(kind: str, choices: Sequence[str] | None, answer: Any) -> int:
    """Normalize stored answer (bool, int index, or choice text) into a 0-based index."""
    options = question_choices(kind, choices)
    if kind == "ox":
        if answer is True or answer == 0 or answer == "O":
            return 0
        if answer is False or answer == 1 or answer == "X":
            return 1
        raise ValueError("ox answer must be a boolean or 0/1")
    if kind not in QUESTION_KINDS:
        raise ValueError(f"kind {kind!r} cannot be used in golden bell")
    if _is_int(answer):
        if 0 <= answer < len(options):
            return answer
        raise ValueError("answer index out of range")
    if isinstance(answer, str) and answer in options:
        return options.index(answer)
    raise ValueError("answer is not one of the choices")


def public_question(seq: int, kind: str, body: str, choices: Sequence[str]) -> dict[str, Any]:
    return {"seq": seq, "kind": kind, "body": body, "choices": list(choices)}


def sum_instance_stats(hashes: Iterable[Mapping[str, str]]) -> dict[str, int]:
    online = 0
    per_sec = 0
    p95 = 0
    for values in hashes:
        online += _to_int(values.get("online"))
        per_sec += _to_int(values.get("answers_per_sec"))
        p95 = max(p95, _to_int(values.get("p95_ms")))
    return {"online": online, "answers_per_sec": per_sec, "p95_ms": p95}


def distribution_of(raw: Mapping[str, str], choice_count: int) -> list[int]:
    out = [0] * max(0, choice_count)
    for key, value in raw.items():
        if key.isascii() and key.isdigit() and int(key) < choice_count:
            out[int(key)] = _to_int(value)
    return out


def redis_time_ms(client: Any) -> int:
    seconds, micros = client.time()
    return int(seconds) * 1000 + int(micros) // 1000


async def async_redis_time_ms(client: Any) -> int:
    seconds, micros = await client.time()
    return int(seconds) * 1000 + int(micros) // 1000


def read_state(client: Any, event_id: int) -> GbState | None:
    return GbState.from_hash(client.hgetall(GbKeys(event_id).state))


async def async_read_state(client: Any, event_id: int) -> GbState | None:
    return GbState.from_hash(await client.hgetall(GbKeys(event_id).state))


# --- Lua scripts (D45, D51: Redis TIME single clock + instant Lua grading) ------------------

_NOW_MS = """
local function now_ms()
  local t = redis.call('TIME')
  return tonumber(t[1]) * 1000 + math.floor(tonumber(t[2]) / 1000)
end
"""

# 1. START_LUA: initialize clean event state and answer_key hash.
# KEYS: state, answer_key, alive, board, nick, eliminated, instances
# ARGV: question_count, time_limit_ms, grace_ms, starts_at_ms, [seq, answer_idx, ...]
# -> 'ok'
START_LUA = """
redis.call('DEL', KEYS[1], KEYS[2], KEYS[3], KEYS[4], KEYS[5], KEYS[6], KEYS[7])
redis.call('HSET', KEYS[1],
  'phase', 'waiting',
  'seq', 0,
  'scored_seq', 0,
  'question_count', ARGV[1],
  'time_limit_ms', ARGV[2],
  'grace_ms', ARGV[3],
  'opened_ts', '',
  'deadline_ts', '',
  'choice_count', 0,
  'starts_at', ARGV[4],
  'question', '',
  'reveal', ''
)
if #ARGV > 4 then
  redis.call('HSET', KEYS[2], unpack(ARGV, 5))
end
return 'ok'
"""

# 2. JOIN_LUA: atomic first-join registration (survivor only if waiting) + ticket issuance.
# KEYS: state, alive, board, nick, ticket
# ARGV: participant_id ('' for host), nickname, ticket_json, ticket_ttl_sec
# -> {'ok', alive 0|1, phase} | {'missing'} | {'ended'}
JOIN_LUA = """
local phase = redis.call('HGET', KEYS[1], 'phase')
if not phase then return {'missing'} end
if phase == 'ended' then return {'ended'} end
local alive = 0
if ARGV[1] ~= '' then
  if redis.call('HSETNX', KEYS[4], ARGV[1], ARGV[2]) == 1 and phase == 'waiting' then
    redis.call('SADD', KEYS[2], ARGV[1])
  end
  redis.call('ZADD', KEYS[3], 'NX', 0, ARGV[1])
  alive = redis.call('SISMEMBER', KEYS[2], ARGV[1])
end
redis.call('SET', KEYS[5], ARGV[3], 'EX', ARGV[4])
return {'ok', alive, phase}
"""

# 3. NEXT_LUA: CAS waiting|reveal (seq == expected) -> question seq+1 using Redis TIME.
# KEYS: state
# ARGV: expected_seq, question_json, choice_count
# -> {'ok', seq, opened_ts, deadline_ts} | {'missing'} | {reason, phase, seq}
NEXT_LUA = (
    _NOW_MS
    + """
local st = redis.call('HMGET', KEYS[1], 'phase', 'seq', 'question_count', 'time_limit_ms')
if not st[1] then return {'missing'} end
local seq = tonumber(st[2])
if (st[1] ~= 'waiting' and st[1] ~= 'reveal') or seq ~= tonumber(ARGV[1]) then
  return {'wrong_phase', st[1], seq}
end
if seq >= tonumber(st[3]) then return {'no_more_questions', st[1], seq} end
local now = now_ms()
local deadline = now + tonumber(st[4])
redis.call('HSET', KEYS[1],
  'phase', 'question',
  'seq', seq + 1,
  'opened_ts', now,
  'deadline_ts', deadline,
  'choice_count', ARGV[3],
  'question', ARGV[2],
  'reveal', ''
)
return {'ok', seq + 1, now, deadline}
"""
)

# 4. ANSWER_LUA (D51/D59): atomic intake + instant grading (correct/dist/ans only).
# Board scoring (ZINCRBY board) is deferred to REVEAL_LUA / END_LUA so pre-reveal board/rank
# never leaks correctness before reveal.
# KEYS: state, alive, answered:s, correct:s, dist:s, ans:s, answer_key
# ARGV: participant_id, seq, answer_idx, canonical_answer_id
# -> {'ack', 1(new)|0(resend), latency_ms, is_correct 0|1} | {'rejected', reason}
ANSWER_LUA = (
    _NOW_MS
    + f"""
local pid = ARGV[1]
local function refuse(reason)
  if redis.call('HGET', KEYS[3], pid) == ARGV[4] then return {{'ack', 0, 0, 0}} end
  return {{'rejected', reason}}
end
local st = redis.call('HMGET', KEYS[1], 'phase', 'seq', 'deadline_ts', 'grace_ms',
  'opened_ts', 'choice_count')
if st[1] ~= 'question' then return refuse('closed') end
local seq = tonumber(ARGV[2])
if tonumber(st[2]) ~= seq then return refuse('stale_seq') end
local now = now_ms()
if now > tonumber(st[3]) + tonumber(st[4]) then return refuse('closed') end
if redis.call('SISMEMBER', KEYS[2], pid) == 0 then return refuse('eliminated') end
local answer = tonumber(ARGV[3])
if not answer or answer < 0 or answer >= tonumber(st[6]) then
  return {{'rejected', 'invalid_answer'}}
end
if redis.call('HSETNX', KEYS[3], pid, ARGV[4]) == 0 then
  if redis.call('HGET', KEYS[3], pid) == ARGV[4] then return {{'ack', 0, 0, 0}} end
  return {{'rejected', 'already_answered'}}
end
local latency = math.min(math.max(0, now - tonumber(st[5])), {MAX_LATENCY_MS})
local key = redis.call('HGET', KEYS[7], tostring(seq))
local is_correct = false
if key and tonumber(key) == answer then
  is_correct = true
  redis.call('SADD', KEYS[4], pid)
end
redis.call('HINCRBY', KEYS[5], tostring(answer), 1)
local record = cjson.encode({{
  answer = answer,
  is_correct = is_correct,
  latency_ms = latency,
  answer_id = ARGV[4],
  received_at = now
}})
redis.call('HSET', KEYS[6], pid, record)
return {{'ack', 1, latency, is_correct and 1 or 0}}
"""
)

_APPLY_BOARD_SCORES = f"""
local function apply_scores(state_key, board_key, correct_key, ans_key, seq)
  local scored_seq = tonumber(redis.call('HGET', state_key, 'scored_seq') or '0')
  if scored_seq >= seq then
    return
  end
  local winners = redis.call('SMEMBERS', correct_key)
  for i = 1, #winners do
    local pid = winners[i]
    local raw_rec = redis.call('HGET', ans_key, pid)
    if raw_rec then
      local rec = cjson.decode(raw_rec)
      local lat = tonumber(rec.latency_ms) or 0
      if lat < 0 then lat = 0 end
      if lat > {MAX_LATENCY_MS} then lat = {MAX_LATENCY_MS} end
      redis.call('ZINCRBY', board_key, {SCORE_UNIT} - lat, pid)
    end
  end
  redis.call('HSET', state_key, 'scored_seq', seq)
end
"""

# 5. REVEAL_LUA (D51/D59): deadline+grace check, board score commit, elimination, reveal JSON.
# KEYS: state, alive, eliminated, answered:s, correct:s, dist:s, board, ans:s
# ARGV: expected_seq, answer_index, explanation
# -> {'ok', reveal_json} | {'missing'} | {'wrong_phase', phase, seq} | {'not_closed', phase, seq}
REVEAL_LUA = (
    _NOW_MS
    + _APPLY_BOARD_SCORES
    + """
local st = redis.call('HMGET', KEYS[1], 'phase', 'seq', 'deadline_ts', 'grace_ms', 'choice_count')
if not st[1] then return {'missing'} end
local seq = tonumber(st[2])
if st[1] ~= 'question' or seq ~= tonumber(ARGV[1]) then
  return {'wrong_phase', st[1], seq}
end
if now_ms() <= tonumber(st[3]) + tonumber(st[4]) then
  return {'not_closed', st[1], seq}
end
apply_scores(KEYS[1], KEYS[7], KEYS[5], KEYS[8], seq)
local out = redis.call('SDIFF', KEYS[2], KEYS[5])
for i = 1, #out, 1000 do
  local last = math.min(i + 999, #out)
  redis.call('SREM', KEYS[2], unpack(out, i, last))
  local pairs_ = {}
  for j = i, last do
    pairs_[#pairs_ + 1] = out[j]
    pairs_[#pairs_ + 1] = seq
  end
  redis.call('HSET', KEYS[3], unpack(pairs_))
end
local cc = tonumber(st[5])
local distribution = {}
for i = 1, cc do distribution[i] = 0 end
local raw = redis.call('HGETALL', KEYS[6])
for i = 1, #raw, 2 do
  local idx = tonumber(raw[i])
  if idx and idx >= 0 and idx < cc then
    distribution[idx + 1] = tonumber(raw[i + 1])
  end
end
local answered = redis.call('HLEN', KEYS[4])
local reveal = cjson.encode({
  seq = seq,
  answer = tonumber(ARGV[2]),
  explanation = ARGV[3],
  distribution = distribution,
  answered = answered,
  correct = redis.call('SCARD', KEYS[5]),
  eliminated = #out,
  alive = redis.call('SCARD', KEYS[2])
})
redis.call('HSET', KEYS[1], 'phase', 'reveal', 'reveal', reveal)
return {'ok', reveal}
"""
)

# 6. END_LUA (D51/D59): CAS waiting|question|reveal -> ended.
# When ending during `question`, commits already-graded scores for current seq once (scored_seq).
# KEYS: state, board, correct:s, ans:s
# ARGV: expected_seq
# -> {'ok', seq, prev_phase} | {'retry_seq', phase, seq} | {'missing'} | {'wrong_phase', phase, seq}
END_LUA = (
    _APPLY_BOARD_SCORES
    + """
local st = redis.call('HMGET', KEYS[1], 'phase', 'seq', 'scored_seq')
if not st[1] then return {'missing'} end
local phase = st[1]
local seq = tonumber(st[2]) or 0
local scored_seq = tonumber(st[3]) or 0
if phase ~= 'waiting' and phase ~= 'question' and phase ~= 'reveal' then
  return {'wrong_phase', phase, seq}
end
if phase == 'question' and seq > 0 and scored_seq < seq then
  if seq ~= tonumber(ARGV[1]) then
    return {'retry_seq', phase, seq}
  end
  apply_scores(KEYS[1], KEYS[2], KEYS[3], KEYS[4], seq)
end
redis.call('HSET', KEYS[1], 'phase', 'ended', 'deadline_ts', '')
return {'ok', seq, phase}
"""
)

# 7. STATS_LUA (D34, D59): per-instance 1-second stats refresh + active instance pruning.
# KEYS: instances, stats:{instance_id}
# ARGV: instance_id, ttl_ms, window_ms, online, answers_per_sec, p95_ms
# -> active instance IDs within window_ms
STATS_LUA = (
    _NOW_MS
    + """
local now = now_ms()
redis.call('HSET', KEYS[2], 'online', ARGV[4], 'answers_per_sec', ARGV[5], 'p95_ms', ARGV[6])
redis.call('PEXPIRE', KEYS[2], ARGV[2])
redis.call('ZADD', KEYS[1], now, ARGV[1])
local cutoff = now - tonumber(ARGV[3])
redis.call('ZREMRANGEBYSCORE', KEYS[1], '-inf', '(' .. cutoff)
return redis.call('ZRANGEBYSCORE', KEYS[1], cutoff, '+inf')
"""
)


_SCRIPT_CACHE: weakref.WeakKeyDictionary[Any, GbScripts] = weakref.WeakKeyDictionary()


@dataclass(frozen=True)
class GbScripts:
    """Registered Lua scripts cached per sync/async redis-py client (EVALSHA + EVAL fallback)."""

    start: Any
    join: Any
    next: Any
    answer: Any
    reveal: Any
    end: Any
    stats: Any

    @classmethod
    def register(cls, client: Any) -> GbScripts:
        cached = _SCRIPT_CACHE.get(client)
        if cached is not None:
            return cached
        scripts = cls(
            start=client.register_script(START_LUA),
            join=client.register_script(JOIN_LUA),
            next=client.register_script(NEXT_LUA),
            answer=client.register_script(ANSWER_LUA),
            reveal=client.register_script(REVEAL_LUA),
            end=client.register_script(END_LUA),
            stats=client.register_script(STATS_LUA),
        )
        with contextlib.suppress(TypeError):
            _SCRIPT_CACHE[client] = scripts
        return scripts


def run_end_lua(client: Any, event_id: int) -> list[Any]:
    """Execute END_LUA with automatic seq retry if `next` raced with `end`."""
    keys = GbKeys(event_id)
    scripts = GbScripts.register(client)
    raw_seq = client.hget(keys.state, "seq")
    seq = int(raw_seq) if raw_seq and str(raw_seq).isdigit() else 0
    for _ in range(4):
        res = scripts.end(
            keys=[keys.state, keys.board, keys.correct(seq), keys.ans(seq)],
            args=[str(seq)],
        )
        if res and res[0] == "retry_seq":
            seq = int(res[2])
            continue
        return list(res)
    return list(res)
