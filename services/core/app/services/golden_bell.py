"""Business logic for the `golden_bell` domain (04-api.md §1 골든벨·관리자, §3 골든벨 진행).

Progression state lives in Redis (``gb:{id}:state``); every check-and-change goes through one
Lua script from :mod:`campus_common.golden_bell` that reads Redis ``TIME`` (D45 H1·H3). The DB
holds the event status (``scheduled``/``live``/``ended``; one ``live`` at a time is the 0007
partial UNIQUE index) and the participants. After a change the Realtime servers are woken
with a ``{kind, seq}`` signal on ``gb:{id}:broadcast`` (M1).
"""

import asyncio
import base64
import binascii
import json
import logging
import secrets
import time
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

from redis.asyncio import Redis
from redis.exceptions import RedisError
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.repositories import golden_bell as repo
from app.schemas.golden_bell import (
    GbAdminEvent,
    GbAdminQuestion,
    GbCreateEventRequest,
    GbEvent,
    GbJoinResult,
    GbLiveState,
    GbMyResult,
    GbParticipant,
    GbPoolQuestion,
    GbRankingItem,
    GbResults,
)
from campus_common import AppError, ErrorCode, get_settings
from campus_common import golden_bell as gb
from campus_common.auth import decode_access_token
from campus_common.models import User
from campus_common.rate_limit import enforce_rate_limit
from campus_common.redis import guest_key

logger = logging.getLogger(__name__)

OPEN_EVENTS_LIMIT = 20
GUEST_TOKEN_MAX_LEN = 256
REVEAL_POLL_SEC = 0.05
WS_PATH = "/rt/v1/golden-bell/{event_id}?ticket={ticket}"

MSG_NOT_FOUND = "골든벨 회차를 찾을 수 없어요."
MSG_NOT_LIVE = "아직 열리지 않았거나 끝난 회차예요."
MSG_WRONG_PHASE = "지금 단계에서는 할 수 없어요."
MSG_NOT_CLOSED = "아직 답안을 받는 중이에요."
MSG_GRADING = "채점이 아직 끝나지 않았어요. 잠시 후 다시 눌러 주세요."
MSG_ANOTHER_LIVE = "이미 진행 중인 회차가 있어요."
MSG_NOT_FINALIZED = "최종 순위를 정리하고 있어요."
MSG_AUTH = "로그인이 필요해요."
MSG_FORBIDDEN = "접근 권한이 없어요."
MSG_VALIDATION = "입력값을 확인해 주세요."


# --- helpers --------------------------------------------------------------------------------


def _ms_to_dt(ms: int | None) -> datetime | None:
    return None if ms is None else datetime.fromtimestamp(ms / 1000, tz=UTC)


def _dt_to_ms(value: datetime) -> int:
    return int(value.timestamp() * 1000)


def _join_url(event_id: int) -> str:
    return f"{get_settings().domain.rstrip('/')}/golden-bell/{event_id}"


def _time_limit_sec(row: repo.EventRow) -> int:
    raw = (row.event.settings or {}).get("time_limit_sec", 15)
    return int(raw) if isinstance(raw, int) else 15


def _event_out(row: repo.EventRow) -> GbEvent:
    e = row.event
    return GbEvent(
        id=e.id,
        title=e.title,
        scheduled_at=e.scheduled_at,
        status=e.status,  # type: ignore[arg-type]
        question_count=row.question_count,
        time_limit_sec=_time_limit_sec(row),
        participant_count=row.participant_count,
        join_url=_join_url(e.id),
    )


def _invalid_state(message: str, **details: Any) -> AppError:
    return AppError(ErrorCode.INVALID_STATE, 409, message, details=details)


def _validation_error(loc: list[str | int], msg: str, kind: str = "value_error") -> AppError:
    return AppError(
        ErrorCode.VALIDATION_FAILED,
        400,
        MSG_VALIDATION,
        details={"errors": [{"loc": [str(p) for p in loc], "msg": msg, "type": kind}]},
    )


def encode_cursor(values: list[Any]) -> str:
    raw = json.dumps(values, separators=(",", ":")).encode()
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def decode_cursor(cursor: str | None, types: tuple[type, ...]) -> list[Any] | None:
    """Opaque keyset cursor -> values of ``types`` (400 when it is not one of ours)."""
    if cursor is None:
        return None
    try:
        padded = cursor + "=" * (-len(cursor) % 4)
        values = json.loads(base64.urlsafe_b64decode(padded.encode()))
        if not isinstance(values, list) or len(values) != len(types):
            raise ValueError("shape")
        out: list[Any] = []
        for value, kind in zip(values, types, strict=True):
            if kind is datetime:
                parsed = datetime.fromisoformat(value)
                if parsed.tzinfo is None:
                    raise ValueError("naive")
                out.append(parsed)
            elif kind is int:
                if not isinstance(value, int) or isinstance(value, bool):
                    raise ValueError("int")
                out.append(value)
            elif not isinstance(value, kind):
                raise ValueError("type")
            else:
                out.append(value)
        return out
    except (ValueError, TypeError, binascii.Error, UnicodeDecodeError):
        raise _validation_error(["query", "cursor"], "잘못된 커서예요.") from None


async def _publish(redis: Redis, event_id: int, kind: str, seq: int) -> None:
    """Wake the Realtime servers. Best effort: they re-read state every second anyway."""
    try:
        await gb.publish(redis, event_id, kind, seq)
    except RedisError as exc:
        logger.warning("golden bell broadcast failed event=%s kind=%s (%s)", event_id, kind, exc)


def _admin_question(row: repo.EventQuestionRow) -> GbAdminQuestion:
    q = row.question
    return GbAdminQuestion(
        seq=row.seq,
        question_id=q.id,
        experiment_slug=row.experiment_slug,
        building_slug=row.building_slug,
        kind=q.kind,  # type: ignore[arg-type]
        body=q.body,
        choices=gb.question_choices(q.kind, q.choices),
        answer=gb.answer_index(q.kind, q.choices, q.answer),
        explanation=q.explanation,
    )


# --- principal (join · results) ---------------------------------------------------------------


@dataclass(frozen=True)
class Principal:
    user: User | None = None
    guest_id: UUID | None = None
    guest_nickname: str | None = None

    @property
    def is_guest(self) -> bool:
        return self.guest_id is not None


async def resolve_principal(
    authorization: str | None,
    session: AsyncSession,
    redis: Redis,
    *,
    expired_guest_is_anonymous: bool,
) -> Principal | None:
    """``Authorization: Bearer <access JWT | guest_token>`` (04-api.md §0, D44(1)).

    A value without a dot is a guest token (Redis ``guest:{token}``). A missing/expired guest
    is 401 for ``join`` and anonymous for ``results`` (D45 M8); a bad/expired JWT is always 401.
    """
    if authorization is None:
        return None
    scheme, _, value = authorization.partition(" ")
    token = value.strip()
    if scheme.lower() != "bearer" or not token:
        raise AppError(ErrorCode.AUTH_REQUIRED, 401, MSG_AUTH)
    if "." not in token:
        data: dict[str, str] = {}
        if len(token) <= GUEST_TOKEN_MAX_LEN:
            data = await redis.hgetall(guest_key(token))
        guest_id = data.get("guest_id")
        if guest_id:
            try:
                return Principal(guest_id=UUID(guest_id), guest_nickname=data.get("nickname"))
            except ValueError:
                logger.warning("guest session without a valid guest_id")
        if expired_guest_is_anonymous:
            return None
        raise AppError(ErrorCode.AUTH_REQUIRED, 401, MSG_AUTH)
    user_id = decode_access_token(token)
    user = await repo.get_active_user(session, user_id)
    if user is None:
        raise AppError(ErrorCode.AUTH_REQUIRED, 401, MSG_AUTH)
    return Principal(user=user)


# --- public ---------------------------------------------------------------------------------


async def _event_or_404(session: AsyncSession, event_id: int) -> repo.EventRow:
    row = await repo.get_event(session, event_id)
    if row is None:
        raise AppError(ErrorCode.NOT_FOUND, 404, MSG_NOT_FOUND)
    return row


async def list_open_events(session: AsyncSession) -> list[GbEvent]:
    return [_event_out(r) for r in await repo.list_open_events(session, OPEN_EVENTS_LIMIT)]


async def get_event(session: AsyncSession, event_id: int) -> GbEvent:
    return _event_out(await _event_or_404(session, event_id))


async def join(
    session: AsyncSession,
    redis: Redis,
    event_id: int,
    principal: Principal,
    mode: str,
) -> GbJoinResult:
    identifier = (
        gb.join_rate_identifier(user_id=principal.user.id)
        if principal.user is not None
        else gb.join_rate_identifier(guest_id=str(principal.guest_id))
    )
    await enforce_rate_limit(redis, gb.JOIN_RATE_SCOPE, identifier, gb.JOIN_RATE_PER_MIN)
    if mode == gb.Role.HOST and (principal.user is None or principal.user.role != "admin"):
        raise AppError(ErrorCode.FORBIDDEN, 403, MSG_FORBIDDEN)
    row = await _event_or_404(session, event_id)
    if row.event.status != "live":
        raise _invalid_state(MSG_NOT_LIVE, status=row.event.status, reason="not_live")

    participant_id: int | None = None
    nickname = ""
    if mode == gb.Role.PLAYER:
        if principal.user is not None:
            nickname = principal.user.nickname
            participant_id = await repo.upsert_participant(
                session, event_id, user_id=principal.user.id
            )
        else:
            nickname = (principal.guest_nickname or "게스트")[:20]
            participant_id = await repo.upsert_participant(
                session, event_id, guest_id=principal.guest_id, guest_nickname=nickname
            )
        await session.commit()

    keys = gb.GbKeys(event_id)
    ticket = secrets.token_urlsafe(24)
    payload = gb.GbTicket(event_id=event_id, participant_id=participant_id, role=mode)
    scripts = gb.GbScripts.register(redis)
    result = await scripts.join(
        keys=[keys.state, keys.alive, keys.board, keys.nick, gb.ticket_key(ticket)],
        args=[
            "" if participant_id is None else participant_id,
            nickname,
            payload.encode(),
            gb.TICKET_TTL_SEC,
        ],
    )
    if result[0] != "ok":  # Redis says ended (or lost) while the DB row is still live
        status = "ended" if result[0] == "ended" else row.event.status
        raise _invalid_state(MSG_NOT_LIVE, status=status, reason="not_live")

    if participant_id is not None:
        # this request may have created the participant: count again for the response
        row = await _event_or_404(session, event_id)
    participant = (
        None
        if participant_id is None
        else GbParticipant(
            id=participant_id,
            nickname=nickname,
            alive=bool(int(result[1])),
            is_guest=principal.is_guest,
        )
    )
    return GbJoinResult(
        ticket=ticket,
        expires_at=datetime.now(UTC) + timedelta(seconds=gb.TICKET_TTL_SEC),
        ws_path=WS_PATH.format(event_id=event_id, ticket=ticket),
        role=mode,  # type: ignore[arg-type]
        participant=participant,
        event=_event_out(row),
    )


async def results(
    session: AsyncSession,
    event_id: int,
    principal: Principal | None,
    *,
    cursor: str | None,
    limit: int,
) -> tuple[GbResults, str | None]:
    row = await _event_or_404(session, event_id)
    if row.event.status != "ended" or row.event.finalized_at is None:
        raise _invalid_state(MSG_NOT_FINALIZED, status=row.event.status, reason="not_finalized")
    after = decode_cursor(cursor, (int, int))
    page = await repo.rankings(
        session, event_id, after=None if after is None else (after[0], after[1]), limit=limit + 1
    )
    next_cursor = None
    if len(page) > limit:
        page = page[:limit]
        last = page[-1].participant
        next_cursor = encode_cursor([last.final_rank or 2**31 - 1, last.id])
    me = None
    if principal is not None:
        mine = await repo.find_participant(
            session,
            event_id,
            user_id=principal.user.id if principal.user is not None else None,
            guest_id=principal.guest_id,
        )
        if mine is not None:
            me = GbMyResult(
                participant_id=mine.id,
                rank=mine.final_rank or row.participant_count,
                score=mine.final_score or 0,
                total_latency_ms=mine.total_latency_ms or 0,
                eliminated_at_seq=mine.eliminated_at_seq,
            )
    return (
        GbResults(
            event_id=event_id,
            question_count=row.question_count,
            participant_count=row.participant_count,
            rankings=[
                GbRankingItem(
                    rank=r.participant.final_rank or row.participant_count,
                    participant_id=r.participant.id,
                    nickname=r.nickname,
                    score=r.participant.final_score or 0,
                    total_latency_ms=r.participant.total_latency_ms or 0,
                    is_guest=r.participant.user_id is None,
                )
                for r in page
            ],
            me=me,
        ),
        next_cursor,
    )


# --- admin: events and question pool ---------------------------------------------------------


async def live_state(redis: Redis, row: repo.EventRow) -> GbLiveState:
    """``GbLiveState`` from Redis state + DB counts (phase null before start)."""
    event = row.event
    grace = get_settings().gb_answer_grace_ms
    state = None
    alive = 0
    if event.status != "scheduled":
        state = await gb.read_state(redis, event.id)
        alive = int(await redis.scard(gb.GbKeys(event.id).alive))
    if state is None:
        phase = None if event.status != "ended" else gb.Phase.ENDED
        return GbLiveState(
            event_id=event.id,
            status=event.status,  # type: ignore[arg-type]
            phase=phase,  # type: ignore[arg-type]
            seq=0,
            question_count=row.question_count,
            deadline_at=None,
            answer_grace_ms=grace,
            alive=alive,
            participant_count=row.participant_count,
        )
    now = await gb.redis_time_ms(redis)
    return GbLiveState(
        event_id=event.id,
        status=event.status,  # type: ignore[arg-type]
        phase=state.phase_at(now),  # type: ignore[arg-type]
        seq=state.seq,
        question_count=row.question_count,
        deadline_at=_ms_to_dt(state.visible_deadline_ts),
        answer_grace_ms=state.grace_ms,
        alive=alive,
        participant_count=row.participant_count,
    )


async def _admin_event(session: AsyncSession, redis: Redis, row: repo.EventRow) -> GbAdminEvent:
    questions = await repo.event_questions(session, row.event.id)
    return GbAdminEvent(
        **_event_out(row).model_dump(),
        questions=[_admin_question(q) for q in questions],
        live=await live_state(redis, row),
    )


async def admin_list_events(
    session: AsyncSession, *, status: str | None, cursor: str | None, limit: int
) -> tuple[list[GbEvent], str | None]:
    after = decode_cursor(cursor, (datetime, int))
    rows = await repo.list_events(
        session,
        status=status,
        after=None if after is None else (after[0], after[1]),
        limit=limit + 1,
    )
    next_cursor = None
    if len(rows) > limit:
        rows = rows[:limit]
        last = rows[-1].event
        next_cursor = encode_cursor([last.scheduled_at.isoformat(), last.id])
    return [_event_out(r) for r in rows], next_cursor


async def admin_create_event(
    session: AsyncSession, redis: Redis, body: GbCreateEventRequest
) -> GbAdminEvent:
    ids = body.question_ids
    seen: set[int] = set()
    for index, qid in enumerate(ids):
        if qid in seen:
            raise _validation_error(["body", "question_ids", index], "같은 문제가 두 번 있어요.")
        seen.add(qid)
    found = await repo.questions_by_ids(session, ids)
    for index, qid in enumerate(ids):
        row = found.get(qid)
        q = row.question if row is not None else None
        if q is None or not q.golden_bell_ok or not q.verified or q.kind not in gb.QUESTION_KINDS:
            raise _validation_error(
                ["body", "question_ids", index], "골든벨에 낼 수 없는 문제예요."
            )
        try:
            gb.answer_index(q.kind, q.choices, q.answer)
        except ValueError:
            raise _validation_error(
                ["body", "question_ids", index], "정답이 선택지에 없는 문제예요."
            ) from None
    event = await repo.create_event(
        session,
        title=body.title,
        scheduled_at=body.scheduled_at,
        time_limit_sec=body.time_limit_sec,
        question_ids=ids,
    )
    await session.commit()
    row = await _event_or_404(session, event.id)
    return await _admin_event(session, redis, row)


async def admin_get_event(session: AsyncSession, redis: Redis, event_id: int) -> GbAdminEvent:
    return await _admin_event(session, redis, await _event_or_404(session, event_id))


async def admin_question_pool(
    session: AsyncSession, *, building_slug: str | None, cursor: str | None, limit: int
) -> tuple[list[GbPoolQuestion], str | None]:
    after = decode_cursor(cursor, (int, int, int, int, str, int))
    rows = await repo.question_pool(
        session,
        building_slug=building_slug,
        after=None if after is None else tuple(after),  # type: ignore[arg-type]
        limit=limit + 1,
    )
    next_cursor = None
    if len(rows) > limit:
        rows = rows[:limit]
        next_cursor = encode_cursor(list(rows[-1][1]))
    out: list[GbPoolQuestion] = []
    for row, _position in rows:
        q = row.question
        try:
            answer = gb.answer_index(q.kind, q.choices, q.answer)
            choices = gb.question_choices(q.kind, q.choices)
        except ValueError:
            logger.warning("golden bell pool: question %s has no usable answer index", q.id)
            continue
        out.append(
            GbPoolQuestion(
                question_id=q.id,
                experiment_slug=row.experiment_slug,
                experiment_title=row.experiment_title,
                building_slug=row.building_slug,
                kind=q.kind,  # type: ignore[arg-type]
                body=q.body,
                choices=choices,
                answer=answer,
                explanation=q.explanation,
            )
        )
    return out, next_cursor


# --- admin: progression (start / next / reveal / end) ----------------------------------------


async def _live_row(session: AsyncSession, event_id: int) -> repo.EventRow:
    row = await _event_or_404(session, event_id)
    if row.event.status != "live":
        raise _invalid_state(MSG_NOT_LIVE, status=row.event.status, reason="not_live")
    return row


def _wrong_phase(state: gb.GbState | None, now_ms: int | None = None) -> AppError:
    """409 for a refused progression step. Redis saying ended (or no state at all) is
    ``not_live`` whatever the DB row says — e.g. a concurrent ``end`` won (D45 N3)."""
    if state is None or state.phase == gb.Phase.ENDED:
        return _invalid_state(
            MSG_NOT_LIVE,
            status="ended" if state is not None else "live",
            reason="not_live",
        )
    phase = state.phase_at(now_ms) if now_ms is not None else state.phase
    return _invalid_state(MSG_WRONG_PHASE, phase=phase, seq=state.seq, reason="wrong_phase")


async def _refused(redis: Redis, event_id: int) -> AppError:
    return _wrong_phase(await gb.read_state(redis, event_id), await gb.redis_time_ms(redis))


async def start(session: AsyncSession, redis: Redis, event_id: int) -> GbLiveState:
    row = await _event_or_404(session, event_id)
    if row.event.status != "scheduled":
        raise _invalid_state(
            MSG_WRONG_PHASE, status=row.event.status, phase=None, reason="wrong_phase"
        )
    questions = await repo.event_questions(session, event_id)
    answer_pairs: list[int] = []
    for q in questions:
        try:
            answer_pairs.extend(
                (q.seq, gb.answer_index(q.question.kind, q.question.choices, q.question.answer))
            )
        except ValueError:
            raise _invalid_state(
                MSG_WRONG_PHASE, reason="wrong_phase", invalid_question_seq=q.seq
            ) from None
    try:
        if not await repo.mark_live(session, event_id):
            await session.rollback()
            raise _invalid_state(MSG_WRONG_PHASE, phase=None, reason="wrong_phase")
    except IntegrityError:
        await session.rollback()
        live_id = await repo.live_event_id(session)
        raise _invalid_state(
            MSG_ANOTHER_LIVE, reason="another_live", live_event_id=live_id
        ) from None
    keys = gb.GbKeys(event_id)
    scripts = gb.GbScripts.register(redis)
    try:
        # inside the DB transaction: if Redis fails, the event stays scheduled
        await scripts.start(
            keys=[
                keys.state,
                keys.answer_key,
                keys.alive,
                keys.board,
                keys.nick,
                keys.eliminated,
                keys.answers,
                keys.instances,
                gb.GB_ACTIVE_KEY,
            ],
            args=[
                event_id,
                len(questions),
                _time_limit_sec(row) * 1000,
                get_settings().gb_answer_grace_ms,
                _dt_to_ms(row.event.scheduled_at),
                gb.GRADER_GROUP,
                *answer_pairs,
            ],
        )
    except BaseException:
        await session.rollback()
        raise
    await session.commit()
    logger.info("golden bell event=%s started (questions=%d)", event_id, len(questions))
    await _publish(redis, event_id, gb.BroadcastKind.STATE, 0)
    return await live_state(redis, await _event_or_404(session, event_id))


async def next_question(session: AsyncSession, redis: Redis, event_id: int) -> GbLiveState:
    row = await _live_row(session, event_id)
    state = await gb.read_state(redis, event_id)
    if (
        state is None
        or state.phase not in (gb.Phase.WAITING, gb.Phase.REVEAL)
        or state.seq >= state.question_count
    ):
        raise _wrong_phase(state, await gb.redis_time_ms(redis))
    found = await repo.event_questions(session, event_id, seq=state.seq + 1)
    if not found:
        raise _wrong_phase(state)
    q = found[0].question
    choices = gb.question_choices(q.kind, q.choices)
    question = gb.public_question(state.seq + 1, q.kind, q.body, choices)
    scripts = gb.GbScripts.register(redis)
    result = await scripts.next(
        keys=[gb.GbKeys(event_id).state],
        args=[state.seq, gb.dump_json(question), len(choices)],
    )
    if result[0] != "ok":
        raise await _refused(redis, event_id)
    seq = int(result[1])
    logger.info("golden bell event=%s question seq=%d", event_id, seq)
    await _publish(redis, event_id, gb.BroadcastKind.QUESTION, seq)
    return await live_state(redis, row)


async def _pending(redis: Redis, keys: gb.GbKeys, seq: int) -> int:
    async with redis.pipeline(transaction=False) as pipe:
        pipe.hlen(keys.answered(seq))
        pipe.scard(keys.graded(seq))
        pipe.scard(keys.failed(seq))
        answered, graded, failed = await pipe.execute()
    return int(answered) - int(graded) - int(failed)


def _not_closed(state: gb.GbState, now_ms: int) -> AppError:
    deadline = _ms_to_dt(state.deadline_ts)
    return _invalid_state(
        MSG_NOT_CLOSED,
        phase=state.phase_at(now_ms),
        seq=state.seq,
        reason="not_closed",
        deadline_at=None if deadline is None else deadline.isoformat().replace("+00:00", "Z"),
        answer_grace_ms=state.grace_ms,
    )


async def reveal(session: AsyncSession, redis: Redis, event_id: int) -> GbLiveState:
    """Run the decision script once; only on ``grading_pending`` poll (at most
    ``REVEAL_WAIT_SEC``) and run it again (D45 N3) — never wait before a deadline."""
    row = await _live_row(session, event_id)
    keys = gb.GbKeys(event_id)
    state = await gb.read_state(redis, event_id)
    if state is None or state.phase != gb.Phase.QUESTION:
        raise _wrong_phase(state, await gb.redis_time_ms(redis))
    seq = state.seq
    found = await repo.event_questions(session, event_id, seq=seq)
    if not found:
        raise _wrong_phase(state)
    q = found[0].question
    answer = gb.answer_index(q.kind, q.choices, q.answer)
    scripts = gb.GbScripts.register(redis)

    async def decide() -> list[Any]:
        return await scripts.reveal(
            keys=[
                keys.state,
                keys.alive,
                keys.eliminated,
                keys.answered(seq),
                keys.graded(seq),
                keys.failed(seq),
                keys.correct(seq),
                keys.dist(seq),
            ],
            args=[seq, answer, q.explanation],
        )

    result = await decide()
    if result[0] == "grading_pending":
        give_up = time.monotonic() + gb.REVEAL_WAIT_SEC
        while await _pending(redis, keys, seq) > 0 and time.monotonic() < give_up:
            await asyncio.sleep(REVEAL_POLL_SEC)
        result = await decide()
    outcome = result[0]
    if outcome == "grading_pending":
        raise _invalid_state(
            MSG_GRADING,
            phase=gb.Phase.CLOSED,
            seq=seq,
            reason="grading_pending",
            pending=int(result[3]),
        )
    if outcome == "not_closed":
        raise _not_closed(state, await gb.redis_time_ms(redis))
    if outcome != "ok":
        raise await _refused(redis, event_id)
    logger.info("golden bell event=%s reveal seq=%d", event_id, seq)
    await _publish(redis, event_id, gb.BroadcastKind.REVEAL, seq)
    return await live_state(redis, row)


async def end(session: AsyncSession, redis: Redis, event_id: int) -> GbLiveState:
    await _live_row(session, event_id)
    keys = gb.GbKeys(event_id)
    scripts = gb.GbScripts.register(redis)
    result = await scripts.end(keys=[keys.state, keys.answers])
    if result[0] != "ok":
        raise await _refused(redis, event_id)
    seq = int(result[1])
    try:
        await repo.mark_ended(session, event_id)
        await session.commit()
    except SQLAlchemyError:
        # Redis already says ended and kind=end is queued; the Worker's final transaction
        # writes status=ended too, so the row catches up.
        await session.rollback()
        logger.exception("golden bell event=%s: could not mark ended in DB", event_id)
    logger.info("golden bell event=%s ended at seq=%d (from %s)", event_id, seq, result[2])
    await _publish(redis, event_id, gb.BroadcastKind.ENDED, seq)
    return await live_state(redis, await _event_or_404(session, event_id))
