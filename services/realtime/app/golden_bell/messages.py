"""Golden bell WS messages (04-api.md §3 "골든벨"): inbound checks and S→C payload builders.

Pure functions only: everything is read from Redis by ``hub.py`` and passed in. Times are
epoch ms; ``server_ts`` is this server's clock (countdown correction only, never a decision).
"""

import time
from dataclasses import dataclass
from typing import Any

from app.ws.codes import BAD_MESSAGE, Close, CloseCode
from app.ws.protocol import ProtocolError, encode_message
from campus_common import golden_bell as gb

ROUTE = "golden_bell"
PATH = "/rt/v1/golden-bell/{event_id}"
TYPES = frozenset({"answer", "ping"})
TOP_N = 10
MAX_TICKET_LEN = 128
MAX_SEQ = 1_000  # far above the 30-question limit; anything larger is never the current seq

INVALID_TICKET = Close(CloseCode.UNAUTHORIZED, "invalid_ticket")
FORBIDDEN = Close(CloseCode.FORBIDDEN, "forbidden")
EVENT_ENDED = Close(CloseCode.NORMAL, "event_ended")

# progression order of a phase (closed is question past its deadline: same step)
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
    """What a connection has been shown: (seq, step). Equal versions = nothing to send."""
    return state.seq, _PHASE_STEP.get(state.phase, 0)


def server_ts() -> int:
    return time.time_ns() // 1_000_000


def parse_event_id(raw: str) -> int | None:
    if not raw.isascii() or not raw.isdigit() or len(raw) > 18:
        return None
    value = int(raw)
    return value if value >= 1 else None


@dataclass(frozen=True)
class AnswerIn:
    seq: int
    answer: int
    answer_id: str  # as the client sent it (echoed back in ack / rejected)
    canonical_id: str  # lowercase hyphenated UUID (stored in answered:{seq})


def _is_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def parse_answer(data: dict[str, Any]) -> AnswerIn:
    """Format check only (missing field / wrong type → 4400); rules are the answer Lua's."""
    seq = data.get("seq")
    answer = data.get("answer")
    answer_id = data.get("answer_id")
    client_ts = data.get("client_ts")
    if not _is_int(seq) or not _is_int(answer):
        raise ProtocolError(BAD_MESSAGE, "answer: seq and answer must be integers")
    canonical = gb.canonical_answer_id(answer_id)
    if canonical is None:
        raise ProtocolError(BAD_MESSAGE, "answer: answer_id must be a UUID")
    if client_ts is not None and (
        isinstance(client_ts, bool) or not isinstance(client_ts, int | float)
    ):
        raise ProtocolError(BAD_MESSAGE, "answer: client_ts must be a number")
    assert isinstance(answer_id, str)
    return AnswerIn(seq=seq, answer=answer, answer_id=answer_id, canonical_id=canonical)


# --- S→C ------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Me:
    """One participant as seen from Redis (``state.me`` / ``board.me`` / ``ended``)."""

    participant_id: int
    nickname: str | None
    alive: bool
    z: float  # board score (0 when missing)
    rank: int
    answered: bool
    eliminated_seq: int | None

    @property
    def score(self) -> int:
        return gb.decode_board_score(self.z)[0]


def state_message(
    state: gb.GbState,
    *,
    event_id: int,
    now_ms: int,
    online: int,
    alive: int,
    role: str,
    me: Me | None,
) -> str:
    return encode_message(
        "state",
        event_id=event_id,
        phase=state.phase_at(now_ms),
        seq=state.seq,
        question_count=state.question_count,
        deadline_ts=state.visible_deadline_ts,
        answer_grace_ms=state.grace_ms,
        server_ts=server_ts(),
        starts_at=state.starts_at,
        online=online,
        alive=alive,
        role=role,
        me=None
        if me is None
        else {
            "participant_id": me.participant_id,
            "nickname": me.nickname,
            "alive": me.alive,
            "score": me.score,
            "answered": me.answered,
        },
    )


def question_message(state: gb.GbState) -> str | None:
    q = state.question
    if not isinstance(q, dict) or state.seq < 1:
        return None
    return encode_message(
        "question",
        seq=state.seq,
        question_count=state.question_count,
        kind=q.get("kind"),
        body=q.get("body"),
        choices=q.get("choices"),
        time_limit_ms=state.time_limit_ms,
        deadline_ts=state.deadline_ts,
        server_ts=server_ts(),
    )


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


def reveal_message(state: gb.GbState) -> str | None:
    r = state.reveal
    if not isinstance(r, dict):
        return None
    return encode_message("reveal", **{f: r.get(f) for f in _REVEAL_FIELDS})


def eliminated_message(seq: int) -> str:
    return encode_message("eliminated", seq=seq)


def top_entries(raw: list[tuple[str, float]], nicknames: list[str | None]) -> list[dict[str, Any]]:
    """``board.top`` from ``ZREVRANGE board 0 9 WITHSCORES``: competition ranks (everyone
    strictly above an entry is earlier in the list, so the ranks match ``ZCOUNT``)."""
    out: list[dict[str, Any]] = []
    rank = 0
    previous: float | None = None
    for index, ((_member, z), nickname) in enumerate(zip(raw, nicknames, strict=True), 1):
        if previous is None or z != previous:
            rank = index
            previous = z
        out.append({"rank": rank, "nickname": nickname, "score": gb.decode_board_score(z)[0]})
    return out


def board_message(top: list[dict[str, Any]], participants: int, me: Me | None) -> str:
    return encode_message(
        "board",
        top=top,
        participants=participants,
        me=None if me is None else {"rank": me.rank, "score": me.score},
    )


def ended_message(participants: int, me: Me | None) -> str:
    return encode_message(
        "ended",
        rank=None if me is None else me.rank,
        score=None if me is None else me.score,
        participants=participants,
    )


def host_stats_message(
    state: gb.GbState,
    *,
    answered: int,
    alive: int,
    distribution: list[int],
    totals: dict[str, int],
    servers: int,
) -> str:
    return encode_message(
        "host_stats",
        seq=state.seq,
        answered=answered,
        alive=alive,
        online=totals.get("online", 0),
        distribution=distribution,
        answers_per_sec=totals.get("answers_per_sec", 0),
        servers=servers,
        p95_ms=totals.get("p95_ms", 0),
        lost=state.lost,
    )


def ack_message(answer: AnswerIn) -> str:
    return encode_message("ack", answer_id=answer.answer_id, seq=answer.seq)


def rejected_message(answer: AnswerIn, reason: str) -> str:
    return encode_message("rejected", answer_id=answer.answer_id, seq=answer.seq, reason=reason)


def pong_message() -> str:
    return encode_message("pong", server_ts=server_ts())
