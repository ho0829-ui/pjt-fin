"""Golden bell (F-GB) code shared by Core, Realtime and Worker.

Pure helpers and the Redis Lua scripts that every service must agree on:

- Redis key names (``GbKeys``; 03-database.md "Redis 키" + D45)
- ``gb:{id}:state`` Hash <-> :class:`GbState` (``closed`` is computed, never stored)
- ``ws_ticket`` JSON (:class:`GbTicket`), the ``gb:{id}:answers`` stream fields,
  the ``gb:{id}:broadcast`` Pub/Sub message (D45 M1: ``{"kind", "seq"}`` only)
- the ``board`` score: correct answers x 10^7 - total latency ms (D44(4), D45 M3)
- answer index rules (``ox`` = ``["O", "X"]``, true -> 0; D45 M4)
- Lua scripts: every time decision uses Redis ``TIME`` inside the script (D45 H1), and
  every check-and-change of the progression is one script (D45 H1·H3, L1)

Deployment assumption: a single (non-cluster) Redis — the scripts touch keys of one event
plus ``gb:active``/ticket keys, exactly like the campus presence script does.
"""

from __future__ import annotations

import json
import uuid
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum
from typing import Any

from redis.asyncio import Redis

from campus_common.redis import (
    GB_EVENT_TTL_SEC,
    GB_TICKET_TTL_SEC,
    gb_alive_key,
    gb_answered_key,
    gb_answers_stream,
    gb_board_key,
    gb_broadcast_channel,
    gb_correct_key,
    gb_dist_key,
    gb_state_key,
    gb_ticket_key,
)

# --- constants ------------------------------------------------------------------------------

SCORE_UNIT = 10_000_000  # board points per correct answer (D44(4))
MAX_LATENCY_MS = SCORE_UNIT - 1  # latency is clamped so one answer never exceeds one unit
GB_ACTIVE_KEY = "gb:active"  # Set of event ids whose answer stream the Worker reads
GRADER_GROUP = "gb-grader"
TICKET_TTL_SEC = GB_TICKET_TTL_SEC  # 30 s, one use (GETDEL)
EVENT_TTL_SEC = GB_EVENT_TTL_SEC  # keys live 1 day after the end (D45 L4)
DLQ_TTL_SEC = 7 * 24 * 60 * 60  # dlq:gb:{id}:answers (D45 L4)
INSTANCE_WINDOW_MS = 10_000  # a Realtime server counts while it refreshed within 10 s (M2)
STATS_TTL_MS = INSTANCE_WINDOW_MS
REVEAL_WAIT_SEC = 3.0  # reveal waits at most this long for grading (D44(6))
JOIN_RATE_SCOPE = "gb_join"
JOIN_RATE_PER_MIN = 30  # per user / guest, not per IP (D44(2))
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


# --- keys -----------------------------------------------------------------------------------


@dataclass(frozen=True)
class GbKeys:
    """Every ``gb:{id}:*`` key of one event (03-database.md + D45)."""

    event_id: int

    @property
    def _p(self) -> str:
        return f"gb:{self.event_id}"

    @property
    def state(self) -> str:
        return gb_state_key(self.event_id)

    @property
    def alive(self) -> str:
        return gb_alive_key(self.event_id)

    @property
    def board(self) -> str:
        return gb_board_key(self.event_id)

    @property
    def answers(self) -> str:
        return gb_answers_stream(self.event_id)

    @property
    def broadcast(self) -> str:
        return gb_broadcast_channel(self.event_id)

    @property
    def eliminated(self) -> str:
        """Hash participant -> seq at which they were eliminated."""
        return f"{self._p}:eliminated"

    @property
    def nick(self) -> str:
        """Hash participant -> nickname (written once, at the first join)."""
        return f"{self._p}:nick"

    @property
    def instances(self) -> str:
        """Sorted Set of Realtime instances, score = Redis TIME ms of their last refresh (M2)."""
        return f"{self._p}:instances"

    @property
    def answer_key(self) -> str:
        """Hash seq -> correct choice index (Core writes it at start; M4)."""
        return f"{self._p}:answer_key"

    @property
    def dlq(self) -> str:
        return f"dlq:{self.answers}"

    def answered(self, seq: int) -> str:
        return gb_answered_key(self.event_id, seq)

    def correct(self, seq: int) -> str:
        return gb_correct_key(self.event_id, seq)

    def dist(self, seq: int) -> str:
        return gb_dist_key(self.event_id, seq)

    def graded(self, seq: int) -> str:
        return f"{self._p}:graded:{seq}"

    def failed(self, seq: int) -> str:
        """Set of participants whose answer could not be graded (sent to the DLQ; H2)."""
        return f"{self._p}:failed:{seq}"

    def stats(self, instance: str) -> str:
        """Hash ``{online, answers_per_sec, p95_ms}`` of one Realtime instance (TTL 10 s)."""
        return f"{self._p}:stats:{instance}"

    def fixed_keys(self) -> list[str]:
        return [
            self.state,
            self.alive,
            self.board,
            self.answers,
            self.eliminated,
            self.nick,
            self.instances,
            self.answer_key,
        ]

    def per_seq_keys(self, seq: int) -> list[str]:
        return [
            self.answered(seq),
            self.correct(seq),
            self.dist(seq),
            self.graded(seq),
            self.failed(seq),
        ]

    def expiring_keys(self, question_count: int) -> list[str]:
        """Keys that get the 1-day TTL when the event is finalized (D45 L4; DLQ separately)."""
        keys = self.fixed_keys()
        for seq in range(1, question_count + 1):
            keys.extend(self.per_seq_keys(seq))
        return keys


def ticket_key(ticket: str) -> str:
    return gb_ticket_key(ticket)


def join_rate_identifier(*, user_id: int | None = None, guest_id: str | None = None) -> str:
    """``rl:gb_join:u:{user_id}`` / ``rl:gb_join:g:{guest_id}`` (D45 L1)."""
    if user_id is not None:
        return f"u:{user_id}"
    if guest_id is not None:
        return f"g:{guest_id}"
    raise ValueError("user_id or guest_id is required")


# --- state hash -----------------------------------------------------------------------------


def _int_or_none(raw: str | None) -> int | None:
    if raw is None or raw == "":
        return None
    return int(raw)


def _json_or_none(raw: str | None) -> Any:
    if raw is None or raw == "":
        return None
    return json.loads(raw)


@dataclass(frozen=True)
class GbState:
    """``gb:{id}:state`` — the only source of the progression (03-database.md + D45).

    Fields beyond the spec table: ``grace_ms`` (GB_ANSWER_GRACE_MS fixed at start, so every
    server judges the deadline alike) and ``lost`` (sum of ``failed:{seq}`` of revealed
    questions, H2). ``started_at`` is not kept (D45: unused).
    """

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
    lost: int = 0

    @classmethod
    def from_hash(cls, data: Mapping[str, str]) -> GbState | None:
        """None when the hash is empty (event never started or keys expired)."""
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
            lost=int(data.get("lost") or 0),
        )

    def to_hash(self) -> dict[str, str]:
        def opt(value: int | None) -> str:
            return "" if value is None else str(value)

        def opt_json(value: Any) -> str:
            return "" if value is None else dump_json(value)

        return {
            "phase": self.phase,
            "seq": str(self.seq),
            "question_count": str(self.question_count),
            "time_limit_ms": str(self.time_limit_ms),
            "grace_ms": str(self.grace_ms),
            "opened_ts": opt(self.opened_ts),
            "deadline_ts": opt(self.deadline_ts),
            "choice_count": str(self.choice_count),
            "starts_at": opt(self.starts_at),
            "question": opt_json(self.question),
            "reveal": opt_json(self.reveal),
            "lost": str(self.lost),
        }

    def phase_at(self, now_ms: int) -> str:
        """Displayed phase: ``closed`` while phase=question and now > deadline_ts."""
        if (
            self.phase == Phase.QUESTION
            and self.deadline_ts is not None
            and now_ms > self.deadline_ts
        ):
            return Phase.CLOSED
        return self.phase

    def accepts_answer_at(self, now_ms: int) -> bool:
        """Answers count while received <= deadline_ts + grace (D44(6))."""
        return (
            self.phase == Phase.QUESTION
            and self.deadline_ts is not None
            and now_ms <= self.deadline_ts + self.grace_ms
        )

    def revealable_at(self, now_ms: int) -> bool:
        return (
            self.phase == Phase.QUESTION
            and self.deadline_ts is not None
            and now_ms > self.deadline_ts + self.grace_ms
        )

    @property
    def visible_deadline_ts(self) -> int | None:
        """``deadline_ts`` shown to clients: null before the first question and after the end;
        kept during ``reveal`` (D45 L3)."""
        if self.phase in (Phase.WAITING, Phase.ENDED):
            return None
        return self.deadline_ts


def dump_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


async def redis_time_ms(redis: Redis) -> int:
    seconds, micros = await redis.time()
    return int(seconds) * 1000 + int(micros) // 1000


async def read_state(redis: Redis, event_id: int) -> GbState | None:
    return GbState.from_hash(await redis.hgetall(gb_state_key(event_id)))


# --- ticket ---------------------------------------------------------------------------------


@dataclass(frozen=True)
class GbTicket:
    """``gb:ticket:{ticket}`` value: ``{event_id, participant_id (host: null), role}``."""

    event_id: int
    participant_id: int | None
    role: str

    def encode(self) -> str:
        return dump_json(
            {"event_id": self.event_id, "participant_id": self.participant_id, "role": self.role}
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


def _is_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


# --- answer stream messages -----------------------------------------------------------------

KIND_ANSWER = "answer"
KIND_END = "end"
ANSWER_FIELDS = (
    "participant_id",
    "seq",
    "answer",
    "answer_id",
    "latency_ms",
    "received_at",
    "instance",
)


class InvalidAnswerMessage(ValueError):
    """A stream entry that cannot be graded. ``participant_id``/``seq`` are set when known so
    the Worker can still record it in ``failed:{seq}`` (D45 H2)."""

    def __init__(self, reason: str, participant_id: int | None, seq: int | None) -> None:
        super().__init__(reason)
        self.participant_id = participant_id
        self.seq = seq


@dataclass(frozen=True)
class AnswerMessage:
    participant_id: int
    seq: int
    answer: int
    answer_id: str
    latency_ms: int
    received_at: int
    instance: str


def _parse_nonneg_int(raw: str | None) -> int | None:
    if raw is None or not raw.isascii() or not raw.isdigit() or len(raw) > 18:
        return None
    return int(raw)


def canonical_answer_id(raw: Any) -> str | None:
    """``answer_id`` (WS ``answer``) as a lowercase hyphenated UUID, None if it is not one.

    Realtime stores this form in ``answered:{seq}`` so a resend matches its first copy."""
    if not isinstance(raw, str) or not 32 <= len(raw) <= 36:
        return None
    try:
        return str(uuid.UUID(raw))
    except ValueError:
        return None


def parse_answer_message(fields: Mapping[str, str]) -> AnswerMessage:
    """Fields of a ``kind=answer`` entry (written by the Realtime answer script)."""
    pid = _parse_nonneg_int(fields.get("participant_id"))
    seq = _parse_nonneg_int(fields.get("seq"))
    if pid is None or pid < 1:
        pid = None
    if seq is None or seq < 1:
        seq = None
    answer = _parse_nonneg_int(fields.get("answer"))
    latency = _parse_nonneg_int(fields.get("latency_ms"))
    received = _parse_nonneg_int(fields.get("received_at"))
    answer_id = fields.get("answer_id") or ""
    if pid is None or seq is None:
        raise InvalidAnswerMessage("participant_id/seq missing or malformed", pid, seq)
    if answer is None or latency is None or received is None or not answer_id:
        raise InvalidAnswerMessage("answer fields missing or malformed", pid, seq)
    canonical = canonical_answer_id(answer_id)
    if canonical is None:
        raise InvalidAnswerMessage("answer_id is not a UUID", pid, seq)
    return AnswerMessage(
        participant_id=pid,
        seq=seq,
        answer=answer,
        answer_id=canonical,
        latency_ms=min(latency, MAX_LATENCY_MS),
        received_at=received,
        instance=fields.get("instance") or "",
    )


# --- broadcast (Pub/Sub) --------------------------------------------------------------------


@dataclass(frozen=True)
class Broadcast:
    kind: str
    seq: int

    def encode(self) -> str:
        return dump_json({"kind": self.kind, "seq": self.seq})

    @classmethod
    def decode(cls, raw: str | bytes) -> Broadcast | None:
        """None for anything malformed (the 1-second loop recovers missed changes anyway)."""
        try:
            data = json.loads(raw)
        except (ValueError, TypeError):
            return None
        if not isinstance(data, dict):
            return None
        kind = data.get("kind")
        seq = data.get("seq")
        if kind not in tuple(BroadcastKind) or not _is_int(seq) or seq < 0:
            return None
        return cls(kind=kind, seq=seq)


def event_id_of_channel(channel: str) -> int | None:
    """``gb:{id}:broadcast`` -> id."""
    parts = channel.split(":")
    if len(parts) != 3 or parts[0] != "gb" or parts[2] != "broadcast":
        return None
    raw = parts[1]
    if not raw.isascii() or not raw.isdigit() or len(raw) > 18:
        return None
    return int(raw)


BROADCAST_PATTERN = "gb:*:broadcast"


async def publish(redis: Redis, event_id: int, kind: str, seq: int) -> None:
    await redis.publish(gb_broadcast_channel(event_id), Broadcast(kind, seq).encode())


# --- scores and ranks -----------------------------------------------------------------------


def board_points(latency_ms: int) -> int:
    """Points one correct answer adds to ``board``: 10^7 - latency (latency clamped >= 0)."""
    return SCORE_UNIT - min(max(0, latency_ms), MAX_LATENCY_MS)


def decode_board_score(z: float | int | None) -> tuple[int, int]:
    """``board`` score -> (correct answers, total latency ms) (D45 M3).

    ``score = ceil(z / 10^7)``, ``total = score * 10^7 - z``; z <= 0 (or missing) -> (0, 0).
    """
    if z is None:
        return 0, 0
    value = round(float(z))
    if value <= 0:
        return 0, 0
    score = (value + SCORE_UNIT - 1) // SCORE_UNIT
    return score, score * SCORE_UNIT - value


def competition_ranks(scores: Iterable[tuple[Any, float | int | None]]) -> dict[Any, int]:
    """Competition ranks (1, 2, 2, 4) from ``board`` scores: higher z first; equal z share."""
    ordered = sorted(((key, round(float(z or 0))) for key, z in scores), key=lambda item: -item[1])
    ranks: dict[Any, int] = {}
    previous: int | None = None
    rank = 0
    for index, (key, z) in enumerate(ordered, start=1):
        if z != previous:
            rank = index
            previous = z
        ranks[key] = rank
    return ranks


# --- questions ------------------------------------------------------------------------------


def question_choices(kind: str, choices: Sequence[str] | None) -> list[str]:
    """Choices shown in golden bell: ``ox`` is always ``["O", "X"]``."""
    if kind == "ox":
        return list(OX_CHOICES)
    if not choices:
        raise ValueError("choice/predict question without choices")
    return [str(choice) for choice in choices]


def answer_index(kind: str, choices: Sequence[str] | None, answer: Any) -> int:
    """Correct choice index: ``ox`` true -> 0, false -> 1; others ``choices.index(answer)``."""
    if kind == "ox":
        if answer is True:
            return 0
        if answer is False:
            return 1
        raise ValueError("ox answer must be a boolean")
    if kind not in QUESTION_KINDS:
        raise ValueError(f"kind {kind!r} cannot be used in golden bell")
    options = question_choices(kind, choices)
    if not isinstance(answer, str) or answer not in options:
        raise ValueError("answer is not one of the choices")
    return options.index(answer)


def public_question(seq: int, kind: str, body: str, choices: Sequence[str]) -> dict[str, Any]:
    """The ``question`` JSON kept in state (no answer, no explanation)."""
    return {"seq": seq, "kind": kind, "body": body, "choices": list(choices)}


# --- Lua scripts ----------------------------------------------------------------------------

_NOW_MS = """
local function now_ms()
  local t = redis.call('TIME')
  return tonumber(t[1]) * 1000 + math.floor(tonumber(t[2]) / 1000)
end
"""

# Core start (after the DB row became live). Fresh state for the event.
# KEYS: state, answer_key, alive, board, nick, eliminated, answers, instances, gb:active
# ARGV: event_id, question_count, time_limit_ms, grace_ms, starts_at_ms, group,
#       then seq, answer_index pairs
# -> 'ok'
START_LUA = """
redis.call('DEL', KEYS[1], KEYS[2], KEYS[3], KEYS[4], KEYS[5], KEYS[6], KEYS[7], KEYS[8])
redis.call('HSET', KEYS[1],
  'phase', 'waiting', 'seq', 0, 'question_count', ARGV[2], 'time_limit_ms', ARGV[3],
  'grace_ms', ARGV[4], 'opened_ts', '', 'deadline_ts', '', 'choice_count', 0,
  'starts_at', ARGV[5], 'question', '', 'reveal', '', 'lost', 0)
if #ARGV > 6 then
  redis.call('HSET', KEYS[2], unpack(ARGV, 7))
end
redis.call('XGROUP', 'CREATE', KEYS[7], ARGV[6], '$', 'MKSTREAM')
redis.call('SADD', KEYS[9], ARGV[1])
return 'ok'
"""

# Core join: Redis side of a join plus the ticket, atomically (D45 L1).
# KEYS: state, alive, board, nick, ticket
# ARGV: participant_id ('' = host ticket), nickname, ticket_json, ticket_ttl_sec
# -> {'ok', alive 0|1, phase} | {'missing'} | {'ended'}
# The first join is the first HSETNX of the nickname; only a first join during
# phase=waiting becomes a survivor, later first joins are spectators (D44(2)).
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

# Core next: CAS waiting|reveal (seq = expected) -> question seq+1 (D45 H1·H3).
# KEYS: state
# ARGV: expected_seq, question_json, choice_count
# -> {'ok', seq, opened_ts, deadline_ts} | {'missing'} | {reason, phase, seq}
#    reason: wrong_phase | no_more_questions (Core answers both with 409 wrong_phase)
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
redis.call('HSET', KEYS[1], 'phase', 'question', 'seq', seq + 1, 'opened_ts', now,
  'deadline_ts', deadline, 'choice_count', ARGV[3], 'question', ARGV[2], 'reveal', '')
return {'ok', seq + 1, now, deadline}
"""
)

# Core reveal, the final decision after polling (D45 H1): still question seq = expected,
# Redis TIME > deadline + grace, nothing left to grade (answered - graded - failed = 0);
# then eliminate alive - correct, record eliminated[pid] = seq, store the reveal JSON.
# KEYS: state, alive, eliminated, answered:s, graded:s, failed:s, correct:s, dist:s
# ARGV: expected_seq, answer_index, explanation
# -> {'ok', reveal_json} | {'missing'} | {'wrong_phase', phase, seq}
#    | {'not_closed', phase, seq} | {'grading_pending', phase, seq, pending}
REVEAL_LUA = (
    _NOW_MS
    + """
local st = redis.call('HMGET', KEYS[1], 'phase', 'seq', 'deadline_ts', 'grace_ms',
  'choice_count', 'lost')
if not st[1] then return {'missing'} end
local seq = tonumber(st[2])
if st[1] ~= 'question' or seq ~= tonumber(ARGV[1]) then
  return {'wrong_phase', st[1], seq}
end
if now_ms() <= tonumber(st[3]) + tonumber(st[4]) then
  return {'not_closed', st[1], seq}
end
local answered = redis.call('HLEN', KEYS[4])
local failed = redis.call('SCARD', KEYS[6])
local pending = answered - redis.call('SCARD', KEYS[5]) - failed
if pending > 0 then return {'grading_pending', st[1], seq, pending} end
local out = redis.call('SDIFF', KEYS[2], KEYS[7])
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
local raw = redis.call('HGETALL', KEYS[8])
for i = 1, #raw, 2 do
  local idx = tonumber(raw[i])
  if idx and idx >= 0 and idx < cc then distribution[idx + 1] = tonumber(raw[i + 1]) end
end
local reveal = cjson.encode({
  seq = seq, answer = tonumber(ARGV[2]), explanation = ARGV[3],
  distribution = distribution, answered = answered,
  correct = redis.call('SCARD', KEYS[7]), eliminated = #out,
  alive = redis.call('SCARD', KEYS[2])
})
redis.call('HSET', KEYS[1], 'phase', 'reveal', 'reveal', reveal,
  'lost', tonumber(st[6] or 0) + failed)
return {'ok', reveal}
"""
)

# Core end: waiting|question|reveal -> ended + kind=end on the answer stream (D45 H2·H4).
# Ending during a question neither reveals it nor eliminates anyone; answers already
# accepted are still graded (they precede kind=end in the stream).
# KEYS: state, answers
# -> {'ok', seq, previous_phase} | {'missing'} | {'wrong_phase', phase, seq}
END_LUA = """
local st = redis.call('HMGET', KEYS[1], 'phase', 'seq')
if not st[1] then return {'missing'} end
local seq = tonumber(st[2])
if st[1] ~= 'waiting' and st[1] ~= 'question' and st[1] ~= 'reveal' then
  return {'wrong_phase', st[1], seq}
end
redis.call('HSET', KEYS[1], 'phase', 'ended', 'deadline_ts', '')
redis.call('XADD', KEYS[2], '*', 'kind', 'end')
return {'ok', seq, st[1]}
"""

# Realtime answer intake, 04-api.md §3 "답안 접수" order: phase -> seq -> received (Redis
# TIME) <= deadline + grace -> alive -> 0 <= answer < choice_count -> HSETNX -> XADD -> dist.
# A refused resend of an answer that was already accepted with the same answer_id gets
# its ack again (D44(5)).
# KEYS: state, alive, answered:s, answers, dist:s   (s = the client's seq)
# ARGV: participant_id, seq, answer, answer_id, instance
# -> {'ack', 1 (new) | 0 (resend), latency_ms} | {'rejected', reason}
ANSWER_LUA = (
    _NOW_MS
    + """
local pid = ARGV[1]
local function refuse(reason)
  if redis.call('HGET', KEYS[3], pid) == ARGV[4] then return {'ack', 0, 0} end
  return {'rejected', reason}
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
if answer < 0 or answer >= tonumber(st[6]) then return {'rejected', 'invalid_answer'} end
if redis.call('HSETNX', KEYS[3], pid, ARGV[4]) == 0 then
  if redis.call('HGET', KEYS[3], pid) == ARGV[4] then return {'ack', 0, 0} end
  return {'rejected', 'already_answered'}
end
local latency = math.max(0, now - tonumber(st[5]))
redis.call('XADD', KEYS[4], '*', 'kind', 'answer', 'participant_id', pid, 'seq', seq,
  'answer', answer, 'answer_id', ARGV[4], 'latency_ms', latency, 'received_at', now,
  'instance', ARGV[5])
redis.call('HINCRBY', KEYS[5], answer, 1)
return {'ack', 1, latency}
"""
)

# Worker grading (idempotent): only the first SADD graded counts (04-api.md §4).
# KEYS: graded:s, correct:s, board, answer_key
# ARGV: participant_id, seq, answer, latency_ms
# -> {graded_now 0|1, correct 0|1} | {-1} when answer_key has no entry for seq
GRADE_LUA = f"""
local key = redis.call('HGET', KEYS[4], ARGV[2])
if not key then return {{-1}} end
local correct = 0
if tonumber(key) == tonumber(ARGV[3]) then correct = 1 end
if redis.call('SADD', KEYS[1], ARGV[1]) == 0 then return {{0, correct}} end
if correct == 1 then
  redis.call('SADD', KEYS[2], ARGV[1])
  local latency = math.min(math.max(0, tonumber(ARGV[4])), {MAX_LATENCY_MS})
  redis.call('ZINCRBY', KEYS[3], {SCORE_UNIT} - latency, ARGV[1])
end
return {{1, correct}}
"""

# Worker: an answer that could not be graded goes to failed:{seq} (unless it was graded).
# KEYS: graded:s, failed:s   ARGV: participant_id   -> 1 when added
FAIL_LUA = """
if redis.call('SISMEMBER', KEYS[1], ARGV[1]) == 1 then return 0 end
return redis.call('SADD', KEYS[2], ARGV[1])
"""

# Realtime 1-second stats (D45 M2): replace this server's stats hash (TTL), refresh its
# score in gb:{id}:instances (Redis TIME), drop stale members, return members in the window.
# KEYS: instances, stats:{me}
# ARGV: me, ttl_ms, window_ms, online, answers_per_sec, p95_ms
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


@dataclass(frozen=True)
class GbScripts:
    """The scripts registered on one client (EVALSHA with automatic EVAL fallback)."""

    start: Any
    join: Any
    next: Any
    reveal: Any
    end: Any
    answer: Any
    grade: Any
    fail: Any
    stats: Any

    @classmethod
    def register(cls, redis: Redis) -> GbScripts:
        return cls(
            start=redis.register_script(START_LUA),
            join=redis.register_script(JOIN_LUA),
            next=redis.register_script(NEXT_LUA),
            reveal=redis.register_script(REVEAL_LUA),
            end=redis.register_script(END_LUA),
            answer=redis.register_script(ANSWER_LUA),
            grade=redis.register_script(GRADE_LUA),
            fail=redis.register_script(FAIL_LUA),
            stats=redis.register_script(STATS_LUA),
        )


def sum_instance_stats(hashes: Iterable[Mapping[str, str]]) -> dict[str, int]:
    """online and answers_per_sec are summed, p95_ms is the max (D45 M2)."""
    online = 0
    per_sec = 0
    p95 = 0
    for values in hashes:
        online += _to_int(values.get("online"))
        per_sec += _to_int(values.get("answers_per_sec"))
        p95 = max(p95, _to_int(values.get("p95_ms")))
    return {"online": online, "answers_per_sec": per_sec, "p95_ms": p95}


def _to_int(raw: str | None) -> int:
    try:
        return int(float(raw)) if raw is not None else 0
    except ValueError:
        return 0


def distribution_of(raw: Mapping[str, str], choice_count: int) -> list[int]:
    """``dist:{seq}`` Hash -> list in choice order (missing indexes are 0)."""
    out = [0] * max(0, choice_count)
    for key, value in raw.items():
        if key.isascii() and key.isdigit() and int(key) < choice_count:
            out[int(key)] = _to_int(value)
    return out
