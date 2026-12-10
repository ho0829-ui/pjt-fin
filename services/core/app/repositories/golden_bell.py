"""DB access for the `golden_bell` domain (03-database.md §8)."""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import Select, case, func, select, tuple_, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from campus_common.golden_bell import QUESTION_KINDS
from campus_common.models import (
    Building,
    Experiment,
    GbEvent,
    GbParticipant,
    GbQuestion,
    Question,
    User,
)

PUBLISHED = "published"


@dataclass(frozen=True)
class EventRow:
    event: GbEvent
    question_count: int
    participant_count: int


@dataclass(frozen=True)
class QuestionRow:
    question: Question
    experiment_slug: str
    experiment_title: str
    building_slug: str


@dataclass(frozen=True)
class EventQuestionRow(QuestionRow):
    seq: int


@dataclass(frozen=True)
class RankingRow:
    participant: GbParticipant
    nickname: str


def _question_count() -> Any:
    return (
        select(func.count())
        .select_from(GbQuestion)
        .where(GbQuestion.event_id == GbEvent.id)
        .scalar_subquery()
    )


def _participant_count() -> Any:
    return (
        select(func.count())
        .select_from(GbParticipant)
        .where(GbParticipant.event_id == GbEvent.id)
        .scalar_subquery()
    )


def _event_rows() -> Select[Any]:
    return select(GbEvent, _question_count(), _participant_count())


def _to_event_rows(rows: Sequence[Any]) -> list[EventRow]:
    return [
        EventRow(event=r[0], question_count=int(r[1]), participant_count=int(r[2])) for r in rows
    ]


async def get_event(session: AsyncSession, event_id: int) -> EventRow | None:
    rows = (await session.execute(_event_rows().where(GbEvent.id == event_id))).all()
    found = _to_event_rows(rows)
    return found[0] if found else None


async def list_open_events(session: AsyncSession, limit: int) -> list[EventRow]:
    """scheduled·live; live first, then scheduled_at, id."""
    stmt = (
        _event_rows()
        .where(GbEvent.status.in_(("scheduled", "live")))
        .order_by(case((GbEvent.status == "live", 0), else_=1), GbEvent.scheduled_at, GbEvent.id)
        .limit(limit)
    )
    return _to_event_rows((await session.execute(stmt)).all())


async def list_events(
    session: AsyncSession,
    *,
    status: str | None,
    after: tuple[datetime, int] | None,
    limit: int,
) -> list[EventRow]:
    """All events, latest scheduled_at first (admin). ``limit`` rows (caller asks one more)."""
    stmt = _event_rows()
    if status is not None:
        stmt = stmt.where(GbEvent.status == status)
    if after is not None:
        stmt = stmt.where(tuple_(GbEvent.scheduled_at, GbEvent.id) < tuple_(*after))
    stmt = stmt.order_by(GbEvent.scheduled_at.desc(), GbEvent.id.desc()).limit(limit)
    return _to_event_rows((await session.execute(stmt)).all())


def _question_select() -> Select[Any]:
    return (
        select(Question, Experiment.slug, Experiment.title, Building.slug)
        .join(Experiment, Experiment.id == Question.experiment_id)
        .join(Building, Building.id == Experiment.building_id)
    )


async def event_questions(
    session: AsyncSession, event_id: int, seq: int | None = None
) -> list[EventQuestionRow]:
    stmt = (
        select(GbQuestion.seq, Question, Experiment.slug, Experiment.title, Building.slug)
        .join(Question, Question.id == GbQuestion.question_id)
        .join(Experiment, Experiment.id == Question.experiment_id)
        .join(Building, Building.id == Experiment.building_id)
        .where(GbQuestion.event_id == event_id)
        .order_by(GbQuestion.seq)
    )
    if seq is not None:
        stmt = stmt.where(GbQuestion.seq == seq)
    return [
        EventQuestionRow(
            seq=r[0], question=r[1], experiment_slug=r[2], experiment_title=r[3], building_slug=r[4]
        )
        for r in (await session.execute(stmt)).all()
    ]


async def questions_by_ids(session: AsyncSession, ids: Sequence[int]) -> dict[int, QuestionRow]:
    stmt = _question_select().where(Question.id.in_(list(ids)), Experiment.status == PUBLISHED)
    return {
        r[0].id: QuestionRow(
            question=r[0], experiment_slug=r[1], experiment_title=r[2], building_slug=r[3]
        )
        for r in (await session.execute(stmt)).all()
    }


async def question_pool(
    session: AsyncSession,
    *,
    building_slug: str | None,
    after: tuple[int, int, int, int, str, int] | None,
    limit: int,
) -> list[tuple[QuestionRow, tuple[int, int, int, int, str, int]]]:
    """golden_bell_ok ∧ verified ∧ published ∧ kind ∈ choice/predict/ox, building → experiment
    sort_order → question key. Returns rows with their keyset position."""
    order = (
        Building.sort_order,
        Building.id,
        Experiment.sort_order,
        Experiment.id,
        Question.key,
        Question.id,
    )
    stmt = (
        select(Question, Experiment.slug, Experiment.title, Building.slug, *order)
        .join(Experiment, Experiment.id == Question.experiment_id)
        .join(Building, Building.id == Experiment.building_id)
        .where(
            Question.golden_bell_ok.is_(True),
            Question.verified.is_(True),
            Question.kind.in_(QUESTION_KINDS),
            Experiment.status == PUBLISHED,
        )
    )
    if building_slug is not None:
        stmt = stmt.where(Building.slug == building_slug)
    if after is not None:
        stmt = stmt.where(tuple_(*order) > tuple_(*after))
    stmt = stmt.order_by(*order).limit(limit)
    out = []
    for r in (await session.execute(stmt)).all():
        row = QuestionRow(
            question=r[0], experiment_slug=r[1], experiment_title=r[2], building_slug=r[3]
        )
        out.append((row, (r[4], r[5], r[6], r[7], r[8], r[9])))
    return out


async def create_event(
    session: AsyncSession,
    *,
    title: str,
    scheduled_at: datetime,
    time_limit_sec: int,
    question_ids: Sequence[int],
) -> GbEvent:
    event = GbEvent(
        title=title,
        scheduled_at=scheduled_at,
        status="scheduled",
        settings={"time_limit_sec": time_limit_sec},
    )
    session.add(event)
    await session.flush()
    session.add_all(
        GbQuestion(event_id=event.id, seq=seq, question_id=qid)
        for seq, qid in enumerate(question_ids, start=1)
    )
    await session.flush()
    return event


async def mark_live(session: AsyncSession, event_id: int) -> bool:
    """scheduled -> live (no commit). False when the row was not scheduled any more.

    Raises IntegrityError when another event is live (``uq_gb_events_single_live``)."""
    result = await session.execute(
        update(GbEvent)
        .where(GbEvent.id == event_id, GbEvent.status == "scheduled")
        .values(status="live", updated_at=func.now())
    )
    return bool(result.rowcount)  # type: ignore[attr-defined]


async def live_event_id(session: AsyncSession) -> int | None:
    return await session.scalar(select(GbEvent.id).where(GbEvent.status == "live").limit(1))


async def mark_ended(session: AsyncSession, event_id: int) -> None:
    await session.execute(
        update(GbEvent)
        .where(GbEvent.id == event_id, GbEvent.status == "live")
        .values(status="ended", updated_at=func.now())
    )


async def get_active_user(session: AsyncSession, user_id: int) -> User | None:
    return await session.scalar(select(User).where(User.id == user_id, User.deleted_at.is_(None)))


async def upsert_participant(
    session: AsyncSession,
    event_id: int,
    *,
    user_id: int | None = None,
    guest_id: UUID | None = None,
    guest_nickname: str | None = None,
) -> int:
    """Idempotent join (partial UNIQUE indexes): the existing participant id or a new one."""
    if user_id is not None:
        stmt = (
            insert(GbParticipant)
            .values(event_id=event_id, user_id=user_id)
            .on_conflict_do_nothing(
                index_elements=["event_id", "user_id"],
                index_where=GbParticipant.user_id.isnot(None),
            )
            .returning(GbParticipant.id)
        )
        where = GbParticipant.user_id == user_id
    else:
        stmt = (
            insert(GbParticipant)
            .values(event_id=event_id, guest_id=guest_id, guest_nickname=guest_nickname)
            .on_conflict_do_nothing(
                index_elements=["event_id", "guest_id"],
                index_where=GbParticipant.guest_id.isnot(None),
            )
            .returning(GbParticipant.id)
        )
        where = GbParticipant.guest_id == guest_id
    new_id = await session.scalar(stmt)
    if new_id is not None:
        return int(new_id)
    existing = await session.scalar(
        select(GbParticipant.id).where(GbParticipant.event_id == event_id, where)
    )
    assert existing is not None
    return int(existing)


async def find_participant(
    session: AsyncSession,
    event_id: int,
    *,
    user_id: int | None = None,
    guest_id: UUID | None = None,
) -> GbParticipant | None:
    if user_id is not None:
        where = GbParticipant.user_id == user_id
    elif guest_id is not None:
        where = GbParticipant.guest_id == guest_id
    else:
        return None
    return await session.scalar(
        select(GbParticipant).where(GbParticipant.event_id == event_id, where)
    )


async def rankings(
    session: AsyncSession,
    event_id: int,
    *,
    after: tuple[int, int] | None,
    limit: int,
) -> list[RankingRow]:
    stmt = (
        select(GbParticipant, func.coalesce(User.nickname, GbParticipant.guest_nickname, ""))
        .outerjoin(User, User.id == GbParticipant.user_id)
        .where(GbParticipant.event_id == event_id)
    )
    rank = func.coalesce(GbParticipant.final_rank, 2**31 - 1)
    if after is not None:
        stmt = stmt.where(tuple_(rank, GbParticipant.id) > tuple_(*after))
    stmt = stmt.order_by(rank, GbParticipant.id).limit(limit)
    return [
        RankingRow(participant=r[0], nickname=r[1]) for r in (await session.execute(stmt)).all()
    ]
