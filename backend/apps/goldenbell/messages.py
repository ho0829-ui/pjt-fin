from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Any

from apps.common.ws.codes import (
    CLOSE_BAD_MESSAGE,
    CLOSE_FORBIDDEN,
    CLOSE_IDLE_TIMEOUT,
    CLOSE_INTERNAL_ERROR,
    CLOSE_INVALID_TICKET,
    CLOSE_MESSAGE_TOO_BIG,
    CLOSE_NORMAL,
    CLOSE_RATE_LIMITED,
    CLOSE_SERVER_RESTART,
    CLOSE_SLOW_CONSUMER,
)
from apps.common.ws.protocol import MAX_INBOUND_BYTES, WsProtocolError
from apps.goldenbell import redis_lua as gb

TOP_N = 10
MAX_TICKET_LEN = 128
INBOUND_TYPES = frozenset({"answer", "ping"})

__all__ = [
    "CLOSE_BAD_MESSAGE",
    "CLOSE_FORBIDDEN",
    "CLOSE_IDLE_TIMEOUT",
    "CLOSE_INTERNAL_ERROR",
    "CLOSE_INVALID_TICKET",
    "CLOSE_MESSAGE_TOO_BIG",
    "CLOSE_NORMAL",
    "CLOSE_RATE_LIMITED",
    "CLOSE_SERVER_RESTART",
    "CLOSE_SLOW_CONSUMER",
    "MAX_INBOUND_BYTES",
    "WsProtocolError",
]

_PHASE_STEP = {
    gb.Phase.WAITING: 0,
    gb.Phase.QUESTION: 1,
    gb.Phase.CLOSED: 1,
    gb.Phase.REVEAL: 2,
    gb.Phase.ENDED: 3,
}
STEP_QUESTION = 1
STEP_REVEAL = 2


def version(state: gb.GbState) -> tuple[int, int]:
    return state.seq, _PHASE_STEP.get(state.phase, 0)


def server_ts() -> int:
    return time.time_ns() // 1_000_000


def parse_event_id(raw: Any) -> int | None:
    text = str(raw) if raw is not None else ""
    if not text.isascii() or not text.isdigit() or len(text) > 18:
        return None
    val = int(text)
    return val if val >= 1 else None


def _is_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


@dataclass(frozen=True)
class AnswerIn:
    seq: int
    answer: int
    answer_id: str
    canonical_id: str


def parse_answer(data: dict[str, Any]) -> AnswerIn:
    seq = data.get("seq")
    answer = data.get("answer")
    answer_id = data.get("answer_id")
    client_ts = data.get("client_ts")
    if not _is_int(seq) or not _is_int(answer):
        raise WsProtocolError(CLOSE_BAD_MESSAGE, "answer: seq and answer must be integers")
    canonical = gb.canonical_answer_id(answer_id)
    if canonical is None:
        raise WsProtocolError(CLOSE_BAD_MESSAGE, "answer: answer_id must be a UUID")
    if client_ts is not None and (
        isinstance(client_ts, bool) or not isinstance(client_ts, int | float)
    ):
        raise WsProtocolError(CLOSE_BAD_MESSAGE, "answer: client_ts must be a number")
    assert isinstance(answer_id, str)
    return AnswerIn(seq=seq, answer=answer, answer_id=answer_id, canonical_id=canonical)


@dataclass(frozen=True)
class Me:
    participant_id: int
    nickname: str | None
    alive: bool
    z: float
    rank: int
    answered: bool
    eliminated_seq: int | None

    @property
    def score(self) -> int:
        return gb.decode_board_score(self.z)[0]


def state_payload(
    state: gb.GbState,
    *,
    event_id: int,
    now_ms: int,
    online: int,
    alive: int,
    role: str,
    me: Me | None,
) -> dict[str, Any]:
    return {
        "type": "state",
        "event_id": event_id,
        "phase": state.phase_at(now_ms),
        "seq": state.seq,
        "question_count": state.question_count,
        "deadline_ts": state.visible_deadline_ts,
        "answer_grace_ms": state.grace_ms,
        "server_ts": server_ts(),
        "starts_at": state.starts_at,
        "online": online,
        "alive": alive,
        "role": role,
        "me": None
        if me is None
        else {
            "participant_id": me.participant_id,
            "nickname": me.nickname,
            "alive": me.alive,
            "score": me.score,
            "answered": me.answered,
        },
    }


def question_payload(state: gb.GbState) -> dict[str, Any] | None:
    q = state.question
    if not isinstance(q, dict) or state.seq < 1:
        return None
    return {
        "type": "question",
        "seq": state.seq,
        "question_count": state.question_count,
        "kind": q.get("kind"),
        "body": q.get("body"),
        "choices": q.get("choices"),
        "time_limit_ms": state.time_limit_ms,
        "deadline_ts": state.deadline_ts,
        "server_ts": server_ts(),
    }


_REVEAL_FIELDS = (
    "seq",
    "answer",
    "explanation",
    "distribution",
    "answered",
    "correct",
    "eliminated",
    "alive",
)


def reveal_payload(state: gb.GbState) -> dict[str, Any] | None:
    r = state.reveal
    if not isinstance(r, dict):
        return None
    return {"type": "reveal", **{f: r.get(f) for f in _REVEAL_FIELDS}}


def eliminated_payload(seq: int) -> dict[str, Any]:
    return {"type": "eliminated", "seq": seq}


def top_entries(
    raw: list[tuple[str, float]],
    nicknames: list[str | None],
) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    rank = 0
    previous: float | None = None
    for index, ((_member, z), nickname) in enumerate(zip(raw, nicknames, strict=True), 1):
        if previous is None or z != previous:
            rank = index
            previous = z
        out.append({"rank": rank, "nickname": nickname, "score": gb.decode_board_score(z)[0]})
    return out


def board_payload(
    top: list[dict[str, Any]],
    participants: int,
    me: Me | None,
) -> dict[str, Any]:
    return {
        "type": "board",
        "top": top,
        "participants": participants,
        "me": None if me is None else {"rank": me.rank, "score": me.score},
    }


def ended_payload(participants: int, me: Me | None) -> dict[str, Any]:
    return {
        "type": "ended",
        "rank": None if me is None else me.rank,
        "score": None if me is None else me.score,
        "participants": participants,
    }


def host_stats_payload(
    state: gb.GbState,
    *,
    answered: int,
    alive: int,
    distribution: list[int],
    totals: dict[str, int],
    servers: int,
) -> dict[str, Any]:
    # D51: instant grading eliminates lost answers; host_stats omits `lost`.
    return {
        "type": "host_stats",
        "seq": state.seq,
        "answered": answered,
        "alive": alive,
        "online": totals.get("online", 0),
        "distribution": distribution,
        "answers_per_sec": totals.get("answers_per_sec", 0),
        "servers": servers,
        "p95_ms": totals.get("p95_ms", 0),
    }


def ack_payload(answer: AnswerIn) -> dict[str, Any]:
    return {"type": "ack", "answer_id": answer.answer_id, "seq": answer.seq}


def rejected_payload(answer: AnswerIn, reason: str) -> dict[str, Any]:
    return {
        "type": "rejected",
        "answer_id": answer.answer_id,
        "seq": answer.seq,
        "reason": reason,
    }


def pong_payload() -> dict[str, Any]:
    return {"type": "pong", "server_ts": server_ts()}
