"""DB access for the `advisor` domain. Core reads tasks and review schedules; the only write is
marking a task `done` (D44(9)). AI `/internal/advisor/run` and the Worker daily job write the
rest."""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from sqlalchemy import Row, Select, and_, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from campus_common.models import (
    AdvisorAssignment,
    Building,
    Concept,
    Experiment,
    ExperimentConcept,
    Question,
    QuestionConcept,
    ReviewSchedule,
)

PUBLISHED = "published"
CONTENT = "content"
DETAIL_QUESTIONS = 5
REVIEW_EXPERIMENTS = 3
REVIEW_QUESTIONS = 3


@dataclass(frozen=True)
class AssignmentRow:
    assignment: AdvisorAssignment
    experiment_slug: str
    experiment_title: str
    type_key: str
    experiment_status: str
    building_slug: str


@dataclass(frozen=True)
class Cursor:
    created_at: datetime
    id: int


def _assignment_query(user_id: int) -> Select[Any]:
    return (
        select(
            AdvisorAssignment,
            Experiment.slug,
            Experiment.title,
            Experiment.type_key,
            Experiment.status,
            Building.slug,
        )
        .join(Experiment, Experiment.id == AdvisorAssignment.experiment_id)
        .join(Building, Building.id == Experiment.building_id)
        .where(AdvisorAssignment.user_id == user_id)
    )


def _row(row: Row[Any]) -> AssignmentRow:
    return AssignmentRow(
        assignment=row[0],
        experiment_slug=row[1],
        experiment_title=row[2],
        type_key=row[3],
        experiment_status=row[4],
        building_slug=row[5],
    )


async def list_assignments(
    session: AsyncSession, user_id: int, *, status: str | None, after: Cursor | None, limit: int
) -> list[AssignmentRow]:
    """Newest first (`created_at DESC, id DESC`); `limit` rows (callers ask for one extra)."""
    stmt = _assignment_query(user_id)
    if status is not None:
        stmt = stmt.where(AdvisorAssignment.status == status)
    if after is not None:
        stmt = stmt.where(
            or_(
                AdvisorAssignment.created_at < after.created_at,
                and_(
                    AdvisorAssignment.created_at == after.created_at,
                    AdvisorAssignment.id < after.id,
                ),
            )
        )
    stmt = stmt.order_by(AdvisorAssignment.created_at.desc(), AdvisorAssignment.id.desc())
    return [_row(r) for r in (await session.execute(stmt.limit(limit))).all()]


async def get_assignment(
    session: AsyncSession, user_id: int, assignment_id: int, *, for_update: bool = False
) -> AssignmentRow | None:
    stmt = (
        _assignment_query(user_id)
        .where(AdvisorAssignment.id == assignment_id)
        .execution_options(populate_existing=True)  # re-read after `mark_done` sees new values
    )
    if for_update:
        stmt = stmt.with_for_update(of=AdvisorAssignment)
    row = (await session.execute(stmt)).first()
    return None if row is None else _row(row)


async def mark_done(session: AsyncSession, assignment_id: int) -> None:
    await session.execute(
        update(AdvisorAssignment)
        .where(AdvisorAssignment.id == assignment_id)
        .values(status="done", updated_at=func.now())
        .execution_options(synchronize_session=False)
    )


async def assignment_questions(
    session: AsyncSession, experiment_id: int, misconception_id: str | None
) -> Sequence[Question]:
    """Questions of the task's misconception (content or AI made), else the experiment's
    content questions — verified only, at most 5 (core.yaml, D45 L6). The caller already
    checked that the experiment is published."""
    base = select(Question).where(
        Question.experiment_id == experiment_id, Question.verified.is_(True)
    )
    if misconception_id is not None:
        found = (
            await session.scalars(
                base.where(Question.misconception == misconception_id)
                .order_by(Question.id)
                .limit(DETAIL_QUESTIONS)
            )
        ).all()
        if found:
            return found
    return (
        await session.scalars(
            base.where(Question.source == CONTENT).order_by(Question.id).limit(DETAIL_QUESTIONS)
        )
    ).all()


async def count_due_reviews(session: AsyncSession, user_id: int, before: datetime) -> int:
    stmt = select(func.count()).where(
        ReviewSchedule.user_id == user_id, ReviewSchedule.next_review_at < before
    )
    return int(await session.scalar(stmt) or 0)


async def due_reviews(
    session: AsyncSession, user_id: int, before: datetime, limit: int
) -> list[tuple[ReviewSchedule, Concept, str]]:
    rows = await session.execute(
        select(ReviewSchedule, Concept, Building.slug)
        .join(Concept, Concept.id == ReviewSchedule.concept_id)
        .join(Building, Building.id == Concept.building_id)
        .where(ReviewSchedule.user_id == user_id, ReviewSchedule.next_review_at < before)
        .order_by(ReviewSchedule.next_review_at, ReviewSchedule.concept_id)
        .limit(limit)
    )
    return [(r[0], r[1], r[2]) for r in rows.all()]


async def review_experiments(
    session: AsyncSession, concept_ids: Sequence[int]
) -> dict[int, list[tuple[str, str, str]]]:
    """Per concept: up to 3 published experiments `(slug, title, type_key)` by `sort_order`."""
    if not concept_ids:
        return {}
    rank = (
        func.row_number()
        .over(
            partition_by=ExperimentConcept.concept_id,
            order_by=(Experiment.sort_order, Experiment.id),
        )
        .label("rank")
    )
    inner = (
        select(
            ExperimentConcept.concept_id,
            Experiment.slug,
            Experiment.title,
            Experiment.type_key,
            rank,
        )
        .join(Experiment, Experiment.id == ExperimentConcept.experiment_id)
        .where(ExperimentConcept.concept_id.in_(concept_ids), Experiment.status == PUBLISHED)
        .subquery()
    )
    rows = await session.execute(
        select(inner.c.concept_id, inner.c.slug, inner.c.title, inner.c.type_key)
        .where(inner.c.rank <= REVIEW_EXPERIMENTS)
        .order_by(inner.c.concept_id, inner.c.rank)
    )
    out: dict[int, list[tuple[str, str, str]]] = {}
    for concept_id, slug, title, type_key in rows:
        out.setdefault(concept_id, []).append((slug, title, type_key))
    return out


async def review_questions(
    session: AsyncSession, concept_ids: Sequence[int]
) -> dict[int, list[Question]]:
    """Per concept: up to 3 verified content questions of published experiments."""
    if not concept_ids:
        return {}
    rank = (
        func.row_number()
        .over(partition_by=QuestionConcept.concept_id, order_by=Question.id)
        .label("rank")
    )
    inner = (
        select(QuestionConcept.concept_id, Question.id.label("question_id"), rank)
        .join(Question, Question.id == QuestionConcept.question_id)
        .join(Experiment, Experiment.id == Question.experiment_id)
        .where(
            QuestionConcept.concept_id.in_(concept_ids),
            Question.source == CONTENT,
            Question.verified.is_(True),
            Experiment.status == PUBLISHED,
        )
        .subquery()
    )
    rows = await session.execute(
        select(inner.c.concept_id, Question)
        .join(Question, Question.id == inner.c.question_id)
        .where(inner.c.rank <= REVIEW_QUESTIONS)
        .order_by(inner.c.concept_id, inner.c.rank)
    )
    out: dict[int, list[Question]] = {}
    for concept_id, question in rows:
        out.setdefault(concept_id, []).append(question)
    return out
