from __future__ import annotations

import base64
import binascii
import json
import logging
import secrets
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import UUID

from asgiref.sync import async_to_sync
from channels.layers import get_channel_layer
from django.conf import settings
from django.db import IntegrityError, connection, transaction
from django.db.models import Case, Count, F, IntegerField, OuterRef, Q, Subquery, Value, When
from django.db.models.functions import Coalesce

from apps.accounts.models import User, UserRole
from apps.common.authentication import GuestPrincipal
from apps.common.exceptions import (
    Conflict,
    ErrorCode,
    Forbidden,
    NotFound,
    ValidationFailed,
)
from apps.common.ratelimit import RateLimitResult, enforce_rate_limit
from apps.common.redis import get_redis
from apps.common.tasks import publish_on_commit
from apps.common.time import utc_now
from apps.goldenbell import redis_lua as gb
from apps.goldenbell.models import GbAnswer, GbEvent, GbEventStatus, GbParticipant, GbQuestion
from apps.goldenbell.question_source import QuestionSnapshot, get_question_source
from apps.goldenbell.tasks import finalize_event_task

logger = logging.getLogger(__name__)

OPEN_EVENTS_LIMIT = 20
STALE_FINALIZE_AGE_SEC = 60
MAX_FINALIZE_FAILURES = 3
DEMO_QUESTIONS_PATH = Path(__file__).resolve().parent / "demo_questions.json"

_SINGLE_LIVE_CONSTRAINT = "gb_events_single_live_uniq"
_PARTICIPANT_USER_CONSTRAINT = "gb_participants_event_user_uniq"
_PARTICIPANT_GUEST_CONSTRAINT = "gb_participants_event_guest_uniq"


def _constraint_name(exc: IntegrityError) -> str:
    cause = getattr(exc, "__cause__", None)
    diag = getattr(cause, "diag", None)
    name = getattr(diag, "constraint_name", None)
    return name.lower() if isinstance(name, str) else ""


def _ms_to_dt(ms: int | None) -> datetime | None:
    return None if ms is None else datetime.fromtimestamp(ms / 1000, tz=UTC)


def _dt_to_ms(value: datetime) -> int:
    return int(value.timestamp() * 1000)


def _join_url(event_id: int) -> str:
    return f"{settings.DOMAIN.rstrip('/')}/golden-bell/{event_id}"


def _ws_path(event_id: int, ticket: str) -> str:
    return f"/ws/golden-bell/{event_id}/?ticket={ticket}"


def _invalid_state(message: str, **details: Any) -> Conflict:
    return Conflict(code=ErrorCode.INVALID_STATE, message=message, details=details)


def _broadcast_signal(event_id: int, kind: str, seq: int) -> None:
    """Push signal-only notification to Channels group `gb.{event_id}` (D59)."""
    layer = get_channel_layer()
    if layer is None:
        return
    try:
        async_to_sync(layer.group_send)(
            gb.group_name(event_id),
            {"type": "gb.signal", "kind": kind, "seq": seq},
        )
    except Exception as exc:
        logger.warning(
            "golden bell group_send failed event=%s kind=%s (%s)",
            event_id,
            kind,
            type(exc).__name__,
        )


def _annotated_events():
    q_count_sq = (
        GbQuestion.objects.filter(event_id=OuterRef("pk"))
        .order_by()
        .values("event_id")
        .annotate(c=Count("id"))
        .values("c")
    )
    p_count_sq = (
        GbParticipant.objects.filter(event_id=OuterRef("pk"))
        .order_by()
        .values("event_id")
        .annotate(c=Count("id"))
        .values("c")
    )
    return GbEvent.objects.annotate(
        question_count=Coalesce(Subquery(q_count_sq, output_field=IntegerField()), Value(0)),
        participant_count=Coalesce(Subquery(p_count_sq, output_field=IntegerField()), Value(0)),
    )


def _get_event_or_404(event_id: int) -> GbEvent:
    event = _annotated_events().filter(pk=event_id).first()
    if event is None:
        raise NotFound(message="골든벨 회차를 찾을 수 없어요.")
    return event


def serialize_event(event: GbEvent) -> dict[str, Any]:
    q_count = getattr(event, "question_count", None)
    if q_count is None:
        q_count = event.questions.count()
    p_count = getattr(event, "participant_count", None)
    if p_count is None:
        p_count = event.participants.count()
    return {
        "id": event.id,
        "title": event.title,
        "scheduled_at": event.scheduled_at,
        "status": event.status,
        "question_count": int(q_count),
        "time_limit_sec": event.time_limit_sec,
        "participant_count": int(p_count),
        "join_url": _join_url(event.id),
    }


def serialize_admin_question(q: GbQuestion) -> dict[str, Any]:
    return {
        "seq": q.seq,
        "question_id": q.question_id,
        "experiment_slug": q.experiment_slug,
        "building_slug": q.building_slug,
        "kind": q.kind,
        "body": q.body,
        "choices": list(q.choices),
        "answer": q.answer,
        "explanation": q.explanation,
    }


def serialize_pool_question(snap: QuestionSnapshot) -> dict[str, Any]:
    return {
        "question_id": snap.question_id,
        "experiment_slug": snap.experiment_slug,
        "experiment_title": snap.experiment_title,
        "building_slug": snap.building_slug,
        "kind": snap.kind,
        "body": snap.body,
        "choices": list(snap.choices),
        "answer": snap.answer,
        "explanation": snap.explanation,
    }


def build_live_state(event: GbEvent) -> dict[str, Any]:
    client = get_redis()
    keys = gb.GbKeys(event.id)
    pipe = client.pipeline(transaction=False)
    pipe.hgetall(keys.state)
    pipe.scard(keys.alive)
    pipe.zcard(keys.board)
    raw_state, alive_count, board_count = pipe.execute()

    state = gb.GbState.from_hash(raw_state)
    q_count = getattr(event, "question_count", None)
    if q_count is None:
        q_count = event.questions.count()
    p_count = getattr(event, "participant_count", None)
    if p_count is None:
        p_count = event.participants.count()

    if state is None:
        return {
            "event_id": event.id,
            "status": event.status,
            "phase": None,
            "seq": 0,
            "question_count": int(q_count),
            "deadline_at": None,
            "answer_grace_ms": int(getattr(settings, "GB_ANSWER_GRACE_MS", 500)),
            "alive": 0,
            "participant_count": int(p_count),
        }

    now_ms = gb.redis_time_ms(client)
    return {
        "event_id": event.id,
        "status": event.status,
        "phase": state.phase_at(now_ms),
        "seq": state.seq,
        "question_count": state.question_count or int(q_count),
        "deadline_at": _ms_to_dt(state.visible_deadline_ts),
        "answer_grace_ms": state.grace_ms,
        "alive": int(alive_count),
        "participant_count": max(int(p_count), int(board_count)),
    }


def serialize_admin_event(event: GbEvent) -> dict[str, Any]:
    data = serialize_event(event)
    questions = list(event.questions.order_by("seq"))
    data["questions"] = [serialize_admin_question(q) for q in questions]
    data["live"] = build_live_state(event)
    return data


# --- Public REST services -------------------------------------------------------------------


def list_open_events() -> list[dict[str, Any]]:
    """Return scheduled & live events (live first, then scheduled_at ASC, max 20)."""
    qs = (
        _annotated_events()
        .filter(status__in=[GbEventStatus.LIVE, GbEventStatus.SCHEDULED])
        .annotate(
            status_order=Case(
                When(status=GbEventStatus.LIVE, then=Value(0)),
                default=Value(1),
                output_field=IntegerField(),
            )
        )
        .order_by("status_order", "scheduled_at", "id")[:OPEN_EVENTS_LIMIT]
    )
    return [serialize_event(ev) for ev in qs]


def get_event_detail(event_id: int) -> dict[str, Any]:
    return serialize_event(_get_event_or_404(event_id))


def _lock_event_for_share(event_id: int) -> GbEvent | None:
    """Lock a GbEvent row with PostgreSQL FOR SHARE inside an active transaction (R1).

    Concurrent joins on the same event do not block each other, while end_event / finalize_event
    (FOR UPDATE) still serialize against active joins (L2).
    """
    table = connection.ops.quote_name(GbEvent._meta.db_table)
    rows = list(GbEvent.objects.raw(f"SELECT * FROM {table} WHERE id = %s FOR SHARE", [event_id]))
    return rows[0] if rows else None


def join_event(
    *,
    event_id: int,
    principal: Any,
    mode: str = gb.Role.PLAYER,
) -> tuple[dict[str, Any], RateLimitResult]:
    """Idempotent join + atomic Redis registration + 1-time ws_ticket issuance."""
    is_guest = isinstance(principal, GuestPrincipal) or bool(getattr(principal, "is_guest", False))

    if is_guest:
        rl_id = gb.join_rate_identifier(guest_id=str(principal.guest_id))
    else:
        rl_id = gb.join_rate_identifier(user_id=int(principal.id))
    rl = enforce_rate_limit(gb.JOIN_RATE_SCOPE, rl_id, gb.JOIN_RATE_PER_MIN)

    if mode == gb.Role.HOST:
        if is_guest or not isinstance(principal, User) or principal.role != UserRole.ADMIN:
            raise Forbidden(code=ErrorCode.FORBIDDEN, message="호스트 권한이 없어요.")

    participant: GbParticipant | None = None
    nickname = ""
    with transaction.atomic():
        event = _lock_event_for_share(event_id)
        if event is None:
            raise NotFound(message="골든벨 회차를 찾을 수 없어요.")
        if event.status != GbEventStatus.LIVE:
            raise _invalid_state("아직 열리지 않았거나 끝난 회차예요.", reason="not_live")

        if mode == gb.Role.PLAYER:
            if is_guest:
                guest_uuid = UUID(str(principal.guest_id))
                nickname = str(principal.nickname)
                try:
                    with transaction.atomic():
                        participant, _ = GbParticipant.objects.get_or_create(
                            event=event,
                            guest_id=guest_uuid,
                            defaults={"guest_nickname": nickname},
                        )
                except IntegrityError as exc:
                    cname = _constraint_name(exc)
                    if (
                        cname == _PARTICIPANT_GUEST_CONSTRAINT
                        or _PARTICIPANT_GUEST_CONSTRAINT in str(exc)
                    ):
                        participant = GbParticipant.objects.get(event=event, guest_id=guest_uuid)
                    else:
                        raise
            else:
                assert isinstance(principal, User)
                nickname = principal.nickname
                try:
                    with transaction.atomic():
                        participant, _ = GbParticipant.objects.get_or_create(
                            event=event,
                            user=principal,
                        )
                except IntegrityError as exc:
                    cname = _constraint_name(exc)
                    if cname == _PARTICIPANT_USER_CONSTRAINT or _PARTICIPANT_USER_CONSTRAINT in str(
                        exc
                    ):
                        participant = GbParticipant.objects.get(event=event, user=principal)
                    else:
                        raise

    ticket_ttl = int(getattr(settings, "GB_TICKET_TTL_SEC", 30))
    ticket = secrets.token_urlsafe(32)
    ticket_payload = gb.GbTicket(
        event_id=event.id,
        participant_id=None if participant is None else participant.id,
        role=mode,
    ).encode()

    client = get_redis()
    keys = gb.GbKeys(event.id)
    scripts = gb.GbScripts.register(client)
    res = scripts.join(
        keys=[keys.state, keys.alive, keys.board, keys.nick, gb.ticket_key(ticket)],
        args=[
            "" if participant is None else str(participant.id),
            nickname,
            ticket_payload,
            str(ticket_ttl),
        ],
    )
    if res[0] != "ok":
        raise _invalid_state("아직 열리지 않았거나 끝난 회차예요.", reason="not_live")

    alive_flag = bool(int(res[1]))
    event.question_count = GbQuestion.objects.filter(event_id=event.id).count()
    event.participant_count = GbParticipant.objects.filter(event_id=event.id).count()
    expires_at = utc_now() + timedelta(seconds=ticket_ttl)
    payload = {
        "ticket": ticket,
        "expires_at": expires_at,
        "ws_path": _ws_path(event.id, ticket),
        "role": mode,
        "participant": None
        if participant is None
        else {
            "id": participant.id,
            "nickname": participant.display_nickname,
            "alive": alive_flag,
            "is_guest": participant.is_guest,
        },
        "event": serialize_event(event),
    }
    return payload, rl


# --- Results cursor pagination --------------------------------------------------------------


def _encode_rank_cursor(rank: int | None, latency_ms: int, pid: int) -> str:
    raw = json.dumps([rank, latency_ms, pid], separators=(",", ":")).encode("ascii")
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _decode_rank_cursor(cursor: str | None) -> tuple[int | None, int, int] | None:
    if cursor is None:
        return None
    if not cursor or not all(c.isalnum() or c in "-_" for c in cursor):
        raise ValidationFailed(details={"cursor": ["유효하지 않은 커서예요."]})
    try:
        padded = cursor + "=" * (-len(cursor) % 4)
        values = json.loads(base64.urlsafe_b64decode(padded.encode("ascii")).decode("ascii"))
    except (ValueError, UnicodeDecodeError, binascii.Error) as exc:
        raise ValidationFailed(details={"cursor": ["유효하지 않은 커서예요."]}) from exc
    if not isinstance(values, list) or len(values) != 3:
        raise ValidationFailed(details={"cursor": ["유효하지 않은 커서예요."]})
    rank_val, lat_val, pid_val = values
    valid_rank = rank_val is None or (
        isinstance(rank_val, int) and not isinstance(rank_val, bool) and rank_val >= 1
    )
    if (
        not valid_rank
        or not isinstance(lat_val, int)
        or isinstance(lat_val, bool)
        or lat_val < 0
        or not isinstance(pid_val, int)
        or isinstance(pid_val, bool)
        or pid_val < 1
    ):
        raise ValidationFailed(details={"cursor": ["유효하지 않은 커서예요."]})
    return (None if rank_val is None else int(rank_val)), int(lat_val), int(pid_val)


def _parse_limit(raw_limit: str | None, *, default: int = 20, max_limit: int = 100) -> int:
    if raw_limit is None or raw_limit == "":
        return default
    try:
        val = int(raw_limit)
    except (TypeError, ValueError) as exc:
        raise ValidationFailed(
            details={"limit": [f"1 이상 {max_limit} 이하의 정수를 입력해 주세요."]}
        ) from exc
    if not (1 <= val <= max_limit):
        raise ValidationFailed(details={"limit": [f"1 이상 {max_limit} 이하의 값이어야 해요."]})
    return val


def get_event_results(
    *,
    event_id: int,
    principal: Any,
    cursor: str | None = None,
    raw_limit: str | None = None,
) -> tuple[dict[str, Any], str | None]:
    event = _get_event_or_404(event_id)
    if event.status != GbEventStatus.ENDED or event.finalized_at is None:
        raise _invalid_state("최종 순위를 정리하고 있어요.", reason="not_finalized")

    limit = _parse_limit(raw_limit, default=20, max_limit=100)
    pos = _decode_rank_cursor(cursor)

    qs = (
        GbParticipant.objects.select_related("user")
        .filter(event=event)
        .order_by(F("final_rank").asc(nulls_last=True), "total_latency_ms", "id")
    )
    if pos is not None:
        c_rank, c_lat, c_id = pos
        if c_rank is None:
            qs = qs.filter(
                Q(final_rank__isnull=True, total_latency_ms__gt=c_lat)
                | Q(final_rank__isnull=True, total_latency_ms=c_lat, id__gt=c_id)
            )
        else:
            qs = qs.filter(
                Q(final_rank__gt=c_rank)
                | Q(final_rank__isnull=True)
                | Q(final_rank=c_rank, total_latency_ms__gt=c_lat)
                | Q(final_rank=c_rank, total_latency_ms=c_lat, id__gt=c_id)
            )

    rows = list(qs[: limit + 1])
    has_more = len(rows) > limit
    page = rows[:limit]

    me_row: GbParticipant | None = None
    if isinstance(principal, GuestPrincipal) or bool(getattr(principal, "is_guest", False)):
        try:
            me_row = GbParticipant.objects.filter(
                event=event, guest_id=UUID(str(principal.guest_id))
            ).first()
        except ValueError:
            me_row = None
    elif isinstance(principal, User) and principal.is_authenticated:
        me_row = GbParticipant.objects.filter(event=event, user=principal).first()

    needs_null_rank = any(p.final_rank is None for p in page) or (
        me_row is not None and me_row.final_rank is None
    )
    fallback_rank = (
        GbParticipant.objects.filter(event=event, final_rank__isnull=False).count() + 1
        if needs_null_rank
        else 1
    )

    rankings = [
        {
            "rank": int(p.final_rank) if p.final_rank is not None else fallback_rank,
            "participant_id": p.id,
            "nickname": p.display_nickname,
            "score": int(p.final_score),
            "total_latency_ms": int(p.total_latency_ms),
            "is_guest": p.is_guest,
        }
        for p in page
    ]
    next_cursor = (
        _encode_rank_cursor(
            None if page[-1].final_rank is None else int(page[-1].final_rank),
            int(page[-1].total_latency_ms),
            int(page[-1].id),
        )
        if has_more and page
        else None
    )

    me = (
        None
        if me_row is None
        else {
            "participant_id": me_row.id,
            "rank": int(me_row.final_rank) if me_row.final_rank is not None else fallback_rank,
            "score": int(me_row.final_score),
            "total_latency_ms": int(me_row.total_latency_ms),
            "eliminated_at_seq": me_row.eliminated_at_seq,
        }
    )

    q_count = int(getattr(event, "question_count", 0))
    p_count = int(getattr(event, "participant_count", 0))
    return (
        {
            "event_id": event.id,
            "question_count": q_count,
            "participant_count": p_count,
            "rankings": rankings,
            "me": me,
        },
        next_cursor,
    )


# --- Admin REST services --------------------------------------------------------------------


def create_event(
    *,
    title: str,
    scheduled_at: datetime,
    time_limit_sec: int,
    question_ids: Sequence[int],
) -> dict[str, Any]:
    source = get_question_source()
    snapshots = source.get_many(question_ids)

    with transaction.atomic():
        event = GbEvent.objects.create(
            title=title,
            scheduled_at=scheduled_at,
            status=GbEventStatus.SCHEDULED,
            settings={"time_limit_sec": time_limit_sec},
        )
        GbQuestion.objects.bulk_create(
            [
                GbQuestion(
                    event=event,
                    seq=seq,
                    question_id=snap.question_id,
                    experiment_slug=snap.experiment_slug,
                    building_slug=snap.building_slug,
                    kind=snap.kind,
                    body=snap.body,
                    choices=list(snap.choices),
                    answer=snap.answer,
                    explanation=snap.explanation,
                )
                for seq, snap in enumerate(snapshots, start=1)
            ]
        )
    return serialize_admin_event(_get_event_or_404(event.id))


def get_admin_event_detail(event_id: int) -> dict[str, Any]:
    return serialize_admin_event(_get_event_or_404(event_id))


def list_question_pool(
    *,
    building_slug: str | None = None,
    cursor: str | None = None,
    raw_limit: str | None = None,
) -> tuple[list[dict[str, Any]], str | None]:
    limit = _parse_limit(raw_limit, default=20, max_limit=100)
    source = get_question_source()
    snapshots, next_cursor = source.pool(
        building_slug=building_slug or None,
        cursor=cursor,
        limit=limit,
    )
    return [serialize_pool_question(s) for s in snapshots], next_cursor


def _wrong_phase(state: gb.GbState | None, now_ms: int | None = None) -> Conflict:
    details: dict[str, Any] = {"reason": "wrong_phase"}
    if state is not None:
        details["phase"] = state.phase if now_ms is None else state.phase_at(now_ms)
        details["seq"] = state.seq
    return _invalid_state("지금 단계에서는 할 수 없어요.", **details)


def start_event(event_id: int) -> dict[str, Any]:
    """scheduled -> live (DB partial UNIQUE enforces 1 live event -> 409 another_live)."""
    try:
        with transaction.atomic():
            event = GbEvent.objects.select_for_update().filter(pk=event_id).first()
            if event is None:
                raise NotFound(message="골든벨 회차를 찾을 수 없어요.")
            if event.status != GbEventStatus.SCHEDULED:
                raise _invalid_state(
                    "이미 시작되었거나 종료된 회차예요.",
                    reason="wrong_phase",
                )
            questions = list(event.questions.order_by("seq"))
            if not questions:
                raise _invalid_state(
                    "출제할 문제가 없는 회차예요.",
                    reason="wrong_phase",
                )

            event.status = GbEventStatus.LIVE
            event.save(update_fields=["status", "updated_at"])

            # Initialize Redis state inside the atomic block so Redis outage rolls back DB.
            client = get_redis()
            keys = gb.GbKeys(event.id)
            scripts = gb.GbScripts.register(client)
            answer_pairs: list[str] = []
            for q in questions:
                answer_pairs.extend([str(q.seq), str(q.answer)])
            grace_ms = int(getattr(settings, "GB_ANSWER_GRACE_MS", 500))
            scripts.start(
                keys=[
                    keys.state,
                    keys.answer_key,
                    keys.alive,
                    keys.board,
                    keys.nick,
                    keys.eliminated,
                    keys.instances,
                ],
                args=[
                    str(len(questions)),
                    str(event.time_limit_sec * 1000),
                    str(grace_ms),
                    str(_dt_to_ms(event.scheduled_at)),
                    *answer_pairs,
                ],
            )
    except IntegrityError as exc:
        cname = _constraint_name(exc)
        if cname == _SINGLE_LIVE_CONSTRAINT or _SINGLE_LIVE_CONSTRAINT in str(exc):
            raise _invalid_state("이미 진행 중인 회차가 있어요.", reason="another_live") from exc
        raise

    logger.info("golden bell event=%s started questions=%s", event_id, len(questions))
    _broadcast_signal(event_id, gb.BroadcastKind.STATE, 0)
    return build_live_state(_get_event_or_404(event_id))


def next_question(event_id: int) -> dict[str, Any]:
    """CAS waiting|reveal -> question (seq+1) with Redis TIME deadline."""
    event = _get_event_or_404(event_id)
    if event.status != GbEventStatus.LIVE:
        raise _invalid_state("아직 열리지 않았거나 끝난 회차예요.", reason="not_live")

    client = get_redis()
    state = gb.read_state(client, event.id)
    if state is None or state.phase == gb.Phase.ENDED:
        raise _invalid_state("아직 열리지 않았거나 끝난 회차예요.", reason="not_live")
    if state.phase not in (gb.Phase.WAITING, gb.Phase.REVEAL) or state.seq >= state.question_count:
        raise _wrong_phase(state, gb.redis_time_ms(client))

    next_seq = state.seq + 1
    question = GbQuestion.objects.filter(event=event, seq=next_seq).first()
    if question is None:
        raise _wrong_phase(state, gb.redis_time_ms(client))

    choices = gb.question_choices(question.kind, question.choices)
    public_q = gb.public_question(next_seq, question.kind, question.body, choices)

    scripts = gb.GbScripts.register(client)
    res = scripts.next(
        keys=[gb.GbKeys(event.id).state],
        args=[str(state.seq), gb.dump_json(public_q), str(len(choices))],
    )
    outcome = res[0]
    if outcome == "missing":
        raise _invalid_state("아직 열리지 않았거나 끝난 회차예요.", reason="not_live")
    if outcome != "ok":
        current = gb.read_state(client, event.id)
        raise _wrong_phase(current, gb.redis_time_ms(client))

    seq = int(res[1])
    logger.info("golden bell event=%s next seq=%s", event_id, seq)
    _broadcast_signal(event_id, gb.BroadcastKind.QUESTION, seq)
    return build_live_state(_get_event_or_404(event_id))


def reveal_question(event_id: int) -> dict[str, Any]:
    """D51 instant reveal Lua: question & TIME > deadline+grace -> reveal + eliminations."""
    event = _get_event_or_404(event_id)
    if event.status != GbEventStatus.LIVE:
        raise _invalid_state("아직 열리지 않았거나 끝난 회차예요.", reason="not_live")

    client = get_redis()
    keys = gb.GbKeys(event.id)
    state = gb.read_state(client, event.id)
    if state is None or state.phase == gb.Phase.ENDED:
        raise _invalid_state("아직 열리지 않았거나 끝난 회차예요.", reason="not_live")
    if state.phase != gb.Phase.QUESTION:
        raise _wrong_phase(state, gb.redis_time_ms(client))

    seq = state.seq
    question = GbQuestion.objects.filter(event=event, seq=seq).first()
    if question is None:
        raise _wrong_phase(state, gb.redis_time_ms(client))

    scripts = gb.GbScripts.register(client)
    res = scripts.reveal(
        keys=[
            keys.state,
            keys.alive,
            keys.eliminated,
            keys.answered(seq),
            keys.correct(seq),
            keys.dist(seq),
            keys.board,
            keys.ans(seq),
        ],
        args=[str(seq), str(question.answer), question.explanation],
    )
    outcome = res[0]
    if outcome == "missing":
        raise _invalid_state("아직 열리지 않았거나 끝난 회차예요.", reason="not_live")
    if outcome == "not_closed":
        now_ms = gb.redis_time_ms(client)
        deadline_dt = _ms_to_dt(state.deadline_ts)
        raise _invalid_state(
            "아직 답안을 받는 중이에요.",
            phase=state.phase_at(now_ms),
            seq=seq,
            reason="not_closed",
            deadline_at=None
            if deadline_dt is None
            else deadline_dt.isoformat().replace("+00:00", "Z"),
            answer_grace_ms=state.grace_ms,
        )
    if outcome != "ok":
        current = gb.read_state(client, event.id)
        raise _wrong_phase(current, gb.redis_time_ms(client))

    logger.info("golden bell event=%s reveal seq=%s", event_id, seq)
    _broadcast_signal(event_id, gb.BroadcastKind.REVEAL, seq)
    return build_live_state(_get_event_or_404(event_id))


def end_event(event_id: int) -> dict[str, Any]:
    """D51/M2: Lua CAS -> ended, save DB status=ended in same request, publish finalize_event.

    Recovery path (M2): if DB is still `live` while Redis is already `ended` or missing,
    completes the DB `ended` transition and schedules finalization idempotently.
    """
    event = _get_event_or_404(event_id)
    if event.status != GbEventStatus.LIVE:
        raise _invalid_state("아직 열리지 않았거나 끝난 회차예요.", reason="not_live")

    client = get_redis()
    res = gb.run_end_lua(client, event.id)
    outcome = res[0]
    recovered = False
    if outcome == "ok":
        seq = int(res[1])
        prev_phase = str(res[2])
    elif outcome == "missing":
        recovered = True
        seq = 0
        prev_phase = "missing"
    elif outcome == "wrong_phase" and len(res) >= 2 and str(res[1]) == gb.Phase.ENDED:
        recovered = True
        seq = int(res[2]) if len(res) >= 3 else 0
        prev_phase = gb.Phase.ENDED
    else:
        current = gb.read_state(client, event.id)
        raise _wrong_phase(current, gb.redis_time_ms(client))

    already_ended = False
    with transaction.atomic():
        locked = GbEvent.objects.select_for_update().filter(pk=event.id).first()
        if locked is None:
            raise NotFound(message="골든벨 회차를 찾을 수 없어요.")
        if locked.status != GbEventStatus.LIVE:
            already_ended = True
        else:
            GbEvent.objects.filter(pk=event.id).update(
                status=GbEventStatus.ENDED,
                updated_at=utc_now(),
            )
            publish_on_commit(finalize_event_task, event_id=event.id)

    if already_ended:
        if outcome == "ok":
            # Redis was already transitioned to ended by this call before Beat updated DB (R5).
            _broadcast_signal(event_id, gb.BroadcastKind.ENDED, seq)
        raise _invalid_state("아직 열리지 않았거나 끝난 회차예요.", reason="not_live")

    logger.info(
        "golden bell event=%s ended seq=%s prev_phase=%s recovered=%s",
        event_id,
        seq,
        prev_phase,
        recovered,
    )
    _broadcast_signal(event_id, gb.BroadcastKind.ENDED, seq)
    return build_live_state(_get_event_or_404(event_id))


# --- Finalization & Beat services (D51) -----------------------------------------------------


@dataclass(frozen=True)
class FinalizeResult:
    found: bool
    recomputed: bool
    participants: int
    answers_saved: int
    question_count: int


def _parse_elim_seq(raw: str | None) -> int | None:
    if raw is None or not raw.isascii() or not raw.isdigit() or len(raw) > 9:
        return None
    return int(raw)


def record_finalize_failure(event_id: int) -> int:
    """Increment `GbEvent.settings.finalize_failures`; log ERROR once when exceeding cap (L9)."""
    with transaction.atomic():
        event = GbEvent.objects.select_for_update().filter(pk=event_id).first()
        if event is None:
            return 0
        new_settings = dict(event.settings or {})
        failures = int(new_settings.get("finalize_failures", 0)) + 1
        new_settings["finalize_failures"] = failures
        event.settings = new_settings
        event.save(update_fields=["settings", "updated_at"])
    if failures == MAX_FINALIZE_FAILURES + 1:
        logger.error(
            "Golden bell event=%s exceeded %s finalize failures; excluded from beat refinalize",
            event_id,
            MAX_FINALIZE_FAILURES,
        )
    return failures


def reset_finalize_failures(event_id: int) -> None:
    """Reset `GbEvent.settings.finalize_failures` for manual CLI recovery (L9)."""
    with transaction.atomic():
        event = GbEvent.objects.select_for_update().filter(pk=event_id).first()
        if event is None:
            return
        new_settings = dict(event.settings or {})
        if new_settings.get("finalize_failures"):
            new_settings["finalize_failures"] = 0
            event.settings = new_settings
            event.save(update_fields=["settings", "updated_at"])


def finalize_event(event_id: int, *, repair: bool = False) -> FinalizeResult:
    """Idempotent finalization: persist gb_answers (ON CONFLICT DO NOTHING), ranks, TTL 1 day.

    Refuses active `live` events unless Redis phase is already `ended` or `repair=True` (L1).
    When `repair=True`, verifies DB status is `live` or `ended` BEFORE executing END_LUA (R4),
    rejecting `scheduled` (or other non-started) events with 409 `not_started` without touching
    Redis or PostgreSQL.
    """
    client = get_redis()
    keys = gb.GbKeys(event_id)

    if repair:
        precheck = GbEvent.objects.filter(pk=event_id).only("id", "status").first()
        if precheck is None:
            return FinalizeResult(
                found=False,
                recomputed=False,
                participants=0,
                answers_saved=0,
                question_count=0,
            )
        if precheck.status not in {GbEventStatus.LIVE, GbEventStatus.ENDED}:
            logger.warning(
                "Refusing finalize_event(repair=True) on non-started event=%s db_status=%s",
                event_id,
                precheck.status,
            )
            raise _invalid_state(
                "시작하지 않은 회차는 복구할 수 없어요.",
                reason="not_started",
            )
        res = gb.run_end_lua(client, event_id)
        if res and res[0] == "ok":
            _broadcast_signal(event_id, gb.BroadcastKind.ENDED, int(res[1]))

    with transaction.atomic():
        event = GbEvent.objects.select_for_update().filter(pk=event_id).first()
        if event is None:
            return FinalizeResult(
                found=False,
                recomputed=False,
                participants=0,
                answers_saved=0,
                question_count=0,
            )

        if repair and event.status not in {GbEventStatus.LIVE, GbEventStatus.ENDED}:
            raise _invalid_state(
                "시작하지 않은 회차는 복구할 수 없어요.",
                reason="not_started",
            )

        if not repair and event.status != GbEventStatus.ENDED:
            state = gb.read_state(client, event_id)
            if state is None or state.phase != gb.Phase.ENDED:
                logger.warning(
                    "Refusing finalize_event on non-ended event=%s db_status=%s redis_phase=%s",
                    event_id,
                    event.status,
                    None if state is None else state.phase,
                )
                raise _invalid_state(
                    "진행 중이거나 시작 전인 회차는 확정할 수 없어요.",
                    reason="not_ended",
                )

        question_count = event.questions.count()
        participants = list(GbParticipant.objects.filter(event=event).order_by("id"))
        valid_pids = {p.id for p in participants}

        # Bulk-insert answers from Redis gb:{id}:ans:{seq} (ON CONFLICT DO NOTHING).
        answer_rows: list[GbAnswer] = []
        if question_count > 0 and valid_pids:
            pipe = client.pipeline(transaction=False)
            for seq in range(1, question_count + 1):
                pipe.hgetall(keys.ans(seq))
            seq_hashes = pipe.execute()

            for seq, raw_map in enumerate(seq_hashes, start=1):
                for pid_str, raw_json in (raw_map or {}).items():
                    if not pid_str.isascii() or not pid_str.isdigit():
                        continue
                    pid = int(pid_str)
                    if pid not in valid_pids:
                        continue
                    try:
                        rec = json.loads(raw_json)
                        answer_id = UUID(str(rec["answer_id"]))
                        ans_val = int(rec["answer"])
                        is_correct = bool(rec["is_correct"])
                        latency_ms = max(0, int(rec["latency_ms"]))
                        received_ms = int(rec["received_at"])
                    except (KeyError, ValueError, TypeError):
                        logger.warning(
                            "Skipping malformed Redis answer event=%s seq=%s pid=%s",
                            event_id,
                            seq,
                            pid,
                        )
                        continue
                    answer_rows.append(
                        GbAnswer(
                            participant_id=pid,
                            seq=seq,
                            answer_id=answer_id,
                            answer=ans_val,
                            is_correct=is_correct,
                            latency_ms=latency_ms,
                            received_at=datetime.fromtimestamp(received_ms / 1000.0, tz=UTC),
                        )
                    )

        if answer_rows:
            GbAnswer.objects.bulk_create(answer_rows, ignore_conflicts=True)

        recomputed = event.finalized_at is None
        now = utc_now()
        if recomputed and participants:
            board_entries = client.zrange(keys.board, 0, -1, withscores=True)
            board = {member: float(score) for member, score in board_entries}
            eliminated = client.hgetall(keys.eliminated)
            z_of = {p.id: board.get(str(p.id)) for p in participants}
            ranks = gb.competition_ranks(z_of.items())

            for p in participants:
                score, total_latency = gb.decode_board_score(z_of[p.id])
                p.final_score = score
                p.total_latency_ms = total_latency
                p.final_rank = ranks[p.id]
                p.eliminated_at_seq = _parse_elim_seq(eliminated.get(str(p.id)))
                p.updated_at = now

            GbParticipant.objects.bulk_update(
                participants,
                [
                    "final_score",
                    "total_latency_ms",
                    "final_rank",
                    "eliminated_at_seq",
                    "updated_at",
                ],
            )

        update_fields = ["status", "finalized_at", "updated_at"]
        event.status = GbEventStatus.ENDED
        if event.finalized_at is None:
            event.finalized_at = now
        if event.settings and event.settings.get("finalize_failures"):
            new_settings = dict(event.settings)
            new_settings["finalize_failures"] = 0
            event.settings = new_settings
            update_fields.append("settings")
        event.save(update_fields=update_fields)

    # Set 1-day TTL on every Redis key belonging to this event after DB commit.
    expiring = keys.expiring_keys(question_count)
    if expiring:
        pipe = client.pipeline(transaction=False)
        for key in expiring:
            pipe.expire(key, gb.EVENT_TTL_SEC)
        pipe.execute()

    logger.info(
        "golden bell finalized event=%s recomputed=%s participants=%s answers=%s",
        event_id,
        recomputed,
        len(participants),
        len(answer_rows),
    )
    return FinalizeResult(
        found=True,
        recomputed=recomputed,
        participants=len(participants),
        answers_saved=len(answer_rows),
        question_count=question_count,
    )


def refinalize_stale_events(*, stale_after_sec: int = STALE_FINALIZE_AGE_SEC) -> int:
    """Re-enqueue finalize_event for ended unfinalized and stuck-live events (D51, M2, L9)."""
    cutoff = utc_now() - timedelta(seconds=stale_after_sec)
    client = get_redis()
    enqueued_ids: list[int] = []

    ended_candidates = list(
        GbEvent.objects.filter(
            status=GbEventStatus.ENDED,
            finalized_at__isnull=True,
            updated_at__lt=cutoff,
        ).order_by("id")
    )
    for ev in ended_candidates:
        failures = int((ev.settings or {}).get("finalize_failures", 0))
        if failures > MAX_FINALIZE_FAILURES:
            continue
        finalize_event_task.delay(event_id=int(ev.id))
        enqueued_ids.append(int(ev.id))

    # M2 safety net: DB is `live` for > stale_after_sec while Redis phase is `ended` or missing.
    live_candidates = list(
        GbEvent.objects.filter(
            status=GbEventStatus.LIVE,
            updated_at__lt=cutoff,
        ).order_by("id")
    )
    for ev in live_candidates:
        failures = int((ev.settings or {}).get("finalize_failures", 0))
        if failures > MAX_FINALIZE_FAILURES:
            continue
        state = gb.read_state(client, ev.id)
        if state is None or state.phase == gb.Phase.ENDED:
            seq = 0 if state is None else int(state.seq)
            with transaction.atomic():
                updated = GbEvent.objects.filter(pk=ev.id, status=GbEventStatus.LIVE).update(
                    status=GbEventStatus.ENDED,
                    updated_at=utc_now(),
                )
                if updated:
                    publish_on_commit(finalize_event_task, event_id=int(ev.id))
                    enqueued_ids.append(int(ev.id))
            if updated:
                _broadcast_signal(int(ev.id), gb.BroadcastKind.ENDED, seq)

    if enqueued_ids:
        logger.info("golden bell refinalize_stale enqueued event_ids=%s", enqueued_ids)
    return len(enqueued_ids)


# --- Demo event creation (D59) --------------------------------------------------------------


def load_demo_questions() -> list[dict[str, Any]]:
    raw = json.loads(DEMO_QUESTIONS_PATH.read_text(encoding="utf-8"))
    if not isinstance(raw, list) or not raw:
        raise ValueError("demo_questions.json must be a non-empty JSON list.")
    return raw


def create_demo_event(
    *,
    questions_count: int = 5,
    time_limit_sec: int = 15,
    title: str = "CS 캠퍼스 데모 골든벨",
    scheduled_at: datetime | None = None,
) -> GbEvent:
    if not (1 <= questions_count <= 30):
        raise ValueError("questions_count must be between 1 and 30.")
    if not (5 <= time_limit_sec <= 60):
        raise ValueError("time_limit_sec must be between 5 and 60.")

    bank = load_demo_questions()
    if questions_count > len(bank):
        raise ValueError(f"demo_questions.json only has {len(bank)} questions.")
    selected = bank[:questions_count]
    when = scheduled_at or utc_now()

    with transaction.atomic():
        event = GbEvent.objects.create(
            title=title[:100],
            scheduled_at=when,
            status=GbEventStatus.SCHEDULED,
            settings={"time_limit_sec": time_limit_sec},
        )
        GbQuestion.objects.bulk_create(
            [
                GbQuestion(
                    event=event,
                    seq=seq,
                    question_id=None,
                    experiment_slug=str(item.get("experiment_slug", "")),
                    building_slug=str(item.get("building_slug", "")),
                    kind=str(item["kind"]),
                    body=str(item["body"]),
                    choices=gb.question_choices(str(item["kind"]), item.get("choices")),
                    answer=gb.answer_index(str(item["kind"]), item.get("choices"), item["answer"]),
                    explanation=str(item.get("explanation", "")),
                )
                for seq, item in enumerate(selected, start=1)
            ]
        )
    return event
