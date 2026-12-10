"""DB access for the advisor. The only writer of ``advisor_assignments``, ``review_schedules``
and (advisor) ``agent_runs`` (D44(9)); Core only reads them (and marks ``done``).

Callers keep transactions short: nothing here is awaited while an LLM call is in flight.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from sqlalchemy import exists, func, select, text, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.advisor.configs import ASSIGNABLE_TYPES
from app.advisor.spaced import ReviewState
from campus_common.models.advisor import AdvisorAssignment, ReviewSchedule
from campus_common.models.ai import AgentRun
from campus_common.models.auth import User
from campus_common.models.campus import Experiment, ExperimentType
from campus_common.models.concepts import Concept, ConceptPrerequisite, ExperimentConcept
from campus_common.models.learning import ExperimentProgress, QuizAttempt
from campus_common.models.quizzes import Question, QuestionConcept

PUBLISHED = "published"
ASSIGNED = "assigned"
KIND_MISCONCEPTION = "misconception_lab"
KIND_REVIEW = "review"


@dataclass(frozen=True, slots=True)
class UserInfo:
    id: int
    verified: bool


@dataclass(frozen=True, slots=True)
class AttemptInfo:
    id: int
    user_id: int
    question_id: int
    is_correct: bool
    hint_level: int
    answer: Any
    context: str
    created_at: datetime


@dataclass(frozen=True, slots=True)
class Misconception:
    id: str
    text: str
    config: dict[str, Any]


@dataclass(frozen=True, slots=True)
class QuestionContext:
    question_id: int
    key: str
    kind: str
    body: str
    choices: list[str] | None
    answer: Any
    misconception_id: str | None
    experiment_id: int
    experiment_slug: str
    experiment_title: str
    experiment_status: str
    type_key: str
    base_config: dict[str, Any]
    config_schema: dict[str, Any]
    misconceptions: tuple[Misconception, ...]

    def find(self, misconception_id: str | None) -> Misconception | None:
        return next((m for m in self.misconceptions if m.id == misconception_id), None)

    @property
    def assignable(self) -> bool:
        return (
            self.experiment_status == PUBLISHED
            and self.type_key in ASSIGNABLE_TYPES
            and bool(self.misconceptions)
        )


@dataclass(frozen=True, slots=True)
class DueConcept:
    concept_id: int
    name: str
    next_review_at: datetime


@dataclass(frozen=True, slots=True)
class ReviewExperiment:
    concept_id: int
    experiment_id: int
    slug: str
    type_key: str
    config: dict[str, Any]
    config_schema: dict[str, Any]


def _misconceptions(raw: Any) -> tuple[Misconception, ...]:
    out: list[Misconception] = []
    for item in raw if isinstance(raw, list) else []:
        if not isinstance(item, dict):
            continue
        mid, text_, config = item.get("id"), item.get("text"), item.get("config")
        if isinstance(mid, str) and isinstance(text_, str) and isinstance(config, dict):
            out.append(Misconception(id=mid, text=text_, config=config))
    return tuple(out)


async def get_user(session: AsyncSession, user_id: int) -> UserInfo | None:
    """Active user (``deleted_at IS NULL``), or ``None`` (unknown or withdrawn)."""
    row = (
        await session.execute(
            select(User.id, User.email_verified_at).where(
                User.id == user_id, User.deleted_at.is_(None)
            )
        )
    ).first()
    return None if row is None else UserInfo(id=row[0], verified=row[1] is not None)


async def get_attempt(session: AsyncSession, attempt_id: int) -> AttemptInfo | None:
    row = await session.get(QuizAttempt, attempt_id)
    if row is None:
        return None
    return AttemptInfo(
        id=row.id,
        user_id=row.user_id,
        question_id=row.question_id,
        is_correct=row.is_correct,
        hint_level=row.hint_level,
        answer=row.answer,
        context=row.context,
        created_at=row.created_at,
    )


async def get_question_context(session: AsyncSession, question_id: int) -> QuestionContext:
    row = (
        await session.execute(
            select(Question, Experiment, ExperimentType.config_schema)
            .join(Experiment, Experiment.id == Question.experiment_id)
            .join(ExperimentType, ExperimentType.key == Experiment.type_key)
            .where(Question.id == question_id)
        )
    ).one()
    q, e, schema = row
    return QuestionContext(
        question_id=q.id,
        key=q.key,
        kind=q.kind,
        body=q.body,
        choices=q.choices,
        answer=q.answer,
        misconception_id=q.misconception,
        experiment_id=e.id,
        experiment_slug=e.slug,
        experiment_title=e.title,
        experiment_status=e.status,
        type_key=e.type_key,
        base_config=e.config,
        config_schema=schema,
        misconceptions=_misconceptions(e.misconceptions),
    )


async def question_concept_ids(
    session: AsyncSession, question_id: int, experiment_id: int
) -> list[int]:
    """The question's concepts; the experiment's when the question has none (e.g. AI made)."""
    ids = list(
        await session.scalars(
            select(QuestionConcept.concept_id)
            .where(QuestionConcept.question_id == question_id)
            .order_by(QuestionConcept.concept_id)
        )
    )
    if ids:
        return ids
    return list(
        await session.scalars(
            select(ExperimentConcept.concept_id)
            .where(ExperimentConcept.experiment_id == experiment_id)
            .order_by(ExperimentConcept.concept_id)
        )
    )


async def lock_user(session: AsyncSession, user_id: int) -> None:
    """Serialize advisor writes of one user until the transaction ends (D45: no migration —
    duplicate assignments are prevented by this lock + an ``assigned`` check)."""
    await session.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
        {"key": f"advisor:user:{user_id}"},
    )


async def get_reviews(
    session: AsyncSession, user_id: int, concept_ids: Sequence[int]
) -> dict[int, ReviewState]:
    rows = await session.scalars(
        select(ReviewSchedule)
        .where(ReviewSchedule.user_id == user_id, ReviewSchedule.concept_id.in_(concept_ids))
        .with_for_update()
    )
    return {
        r.concept_id: ReviewState(
            interval_days=r.interval_days,
            ease=r.ease,
            streak=r.streak,
            next_review_at=r.next_review_at,
        )
        for r in rows
    }


async def upsert_review(
    session: AsyncSession, user_id: int, concept_id: int, state: ReviewState
) -> None:
    values = {
        "next_review_at": state.next_review_at,
        "interval_days": state.interval_days,
        "ease": state.ease,
        "streak": state.streak,
    }
    stmt = pg_insert(ReviewSchedule).values(user_id=user_id, concept_id=concept_id, **values)
    await session.execute(
        stmt.on_conflict_do_update(
            index_elements=[ReviewSchedule.user_id, ReviewSchedule.concept_id],
            set_={**values, "updated_at": func.now()},
        )
    )


async def assigned_misconception_ids(
    session: AsyncSession, user_id: int, experiment_id: int
) -> set[str]:
    rows = await session.scalars(
        select(AdvisorAssignment.misconception_id).where(
            AdvisorAssignment.user_id == user_id,
            AdvisorAssignment.experiment_id == experiment_id,
            AdvisorAssignment.status == ASSIGNED,
            AdvisorAssignment.misconception_id.is_not(None),
        )
    )
    return {m for m in rows if m is not None}


async def has_assigned(
    session: AsyncSession, user_id: int, experiment_id: int, misconception_id: str | None
) -> bool:
    """The duplicate rule: an ``assigned`` task for (user, experiment, misconception)
    (``NULL`` misconception = review task)."""
    mid = (
        AdvisorAssignment.misconception_id.is_(None)
        if misconception_id is None
        else AdvisorAssignment.misconception_id == misconception_id
    )
    stmt = select(
        exists().where(
            AdvisorAssignment.user_id == user_id,
            AdvisorAssignment.experiment_id == experiment_id,
            AdvisorAssignment.status == ASSIGNED,
            mid,
        )
    )
    return bool(await session.scalar(stmt))


async def has_open_review(session: AsyncSession, user_id: int) -> bool:
    """Any ``assigned`` review task (kind ``review``): the daily job makes one at a time."""
    stmt = select(
        exists().where(
            AdvisorAssignment.user_id == user_id,
            AdvisorAssignment.kind == KIND_REVIEW,
            AdvisorAssignment.status == ASSIGNED,
        )
    )
    return bool(await session.scalar(stmt))


async def insert_agent_run(
    session: AsyncSession,
    *,
    user_id: int,
    trigger: str,
    steps: list[dict[str, Any]],
    status: str,
    tokens: int,
) -> int:
    run = AgentRun(user_id=user_id, trigger=trigger, steps=steps, status=status, tokens=tokens)
    session.add(run)
    await session.flush()
    return run.id


async def update_agent_run(
    session: AsyncSession, run_id: int, steps: list[dict[str, Any]], tokens: int
) -> None:
    await session.execute(
        update(AgentRun)
        .where(AgentRun.id == run_id)
        .values(steps=list(steps), tokens=tokens, updated_at=func.now())
    )


async def insert_assignment(
    session: AsyncSession,
    *,
    user_id: int,
    experiment_id: int,
    kind: str,
    simulator_config: dict[str, Any],
    misconception_id: str | None,
    misconception: str | None,
    reason: str,
    due_at: datetime,
    agent_run_id: int,
) -> int:
    row = AdvisorAssignment(
        user_id=user_id,
        experiment_id=experiment_id,
        kind=kind,
        simulator_config=simulator_config,
        misconception_id=misconception_id,
        misconception=misconception,
        reason=reason,
        status=ASSIGNED,
        due_at=due_at,
        agent_run_id=agent_run_id,
    )
    session.add(row)
    await session.flush()
    return row.id


# -- live tools (read only) -----------------------------------------------------------


async def recent_wrong_answers(
    session: AsyncSession, user_id: int, experiment_id: int, limit: int = 5
) -> list[dict[str, Any]]:
    rows = await session.execute(
        select(QuizAttempt.answer, Question.key, Question.kind, Question.body)
        .add_columns(Question.choices, Question.answer, Question.misconception)
        .join(Question, Question.id == QuizAttempt.question_id)
        .where(
            QuizAttempt.user_id == user_id,
            QuizAttempt.is_correct.is_(False),
            Question.experiment_id == experiment_id,
        )
        .order_by(QuizAttempt.created_at.desc(), QuizAttempt.id.desc())
        .limit(limit)
    )
    return [
        {
            "question_key": key,
            "kind": kind,
            "body": body,
            "choices": choices,
            "chosen": chosen,
            "correct": correct,
            "misconception_id": mid,
        }
        for chosen, key, kind, body, choices, correct, mid in rows
    ]


async def learning_history(
    session: AsyncSession, user_id: int, experiment_id: int
) -> dict[str, Any]:
    totals = (
        await session.execute(
            select(
                func.count(QuizAttempt.id),
                func.count(QuizAttempt.id).filter(QuizAttempt.is_correct.is_(True)),
            )
            .join(Question, Question.id == QuizAttempt.question_id)
            .where(QuizAttempt.user_id == user_id, Question.experiment_id == experiment_id)
        )
    ).one()
    progress = await session.get(ExperimentProgress, (user_id, experiment_id))
    return {
        "attempts": int(totals[0]),
        "correct": int(totals[1]),
        "status": progress.status if progress is not None else "not_started",
        "best_score": progress.best_score if progress is not None else None,
    }


async def prerequisites(session: AsyncSession, concept_ids: Sequence[int]) -> list[dict[str, Any]]:
    if not concept_ids:
        return []
    concepts = {
        c.id: c for c in await session.scalars(select(Concept).where(Concept.id.in_(concept_ids)))
    }
    pre = Concept.__table__.alias("pre")
    rows = await session.execute(
        select(ConceptPrerequisite.concept_id, pre.c.slug, pre.c.name)
        .join(pre, pre.c.id == ConceptPrerequisite.prerequisite_id)
        .where(ConceptPrerequisite.concept_id.in_(concept_ids))
        .order_by(ConceptPrerequisite.concept_id, pre.c.slug)
    )
    needs: dict[int, list[dict[str, str]]] = {}
    for concept_id, slug, name in rows:
        needs.setdefault(concept_id, []).append({"slug": slug, "name": name})
    return [
        {"slug": c.slug, "name": c.name, "prerequisites": needs.get(c.id, [])}
        for cid in concept_ids
        if (c := concepts.get(cid)) is not None
    ]


# -- schedule (daily) -------------------------------------------------------------------


async def due_concepts(
    session: AsyncSession, user_id: int, before: datetime, limit: int
) -> list[DueConcept]:
    rows = await session.execute(
        select(ReviewSchedule.concept_id, Concept.name, ReviewSchedule.next_review_at)
        .join(Concept, Concept.id == ReviewSchedule.concept_id)
        .where(ReviewSchedule.user_id == user_id, ReviewSchedule.next_review_at < before)
        .order_by(ReviewSchedule.next_review_at, ReviewSchedule.concept_id)
        .limit(limit)
    )
    return [DueConcept(concept_id=c, name=n, next_review_at=t) for c, n, t in rows]


async def review_experiments(
    session: AsyncSession, concept_ids: Sequence[int]
) -> list[ReviewExperiment]:
    """Published, assignable experiments of the concepts that have a verified question,
    in concept order (as given) then ``sort_order``."""
    if not concept_ids:
        return []
    has_question = exists().where(
        Question.experiment_id == Experiment.id, Question.verified.is_(True)
    )
    rows = await session.execute(
        select(
            ExperimentConcept.concept_id,
            Experiment.id,
            Experiment.slug,
            Experiment.type_key,
            Experiment.config,
            ExperimentType.config_schema,
        )
        .join(Experiment, Experiment.id == ExperimentConcept.experiment_id)
        .join(ExperimentType, ExperimentType.key == Experiment.type_key)
        .where(
            ExperimentConcept.concept_id.in_(concept_ids),
            Experiment.status == PUBLISHED,
            Experiment.type_key.in_(sorted(ASSIGNABLE_TYPES)),
            has_question,
        )
        .order_by(Experiment.sort_order, Experiment.id)
    )
    order = {cid: i for i, cid in enumerate(concept_ids)}
    found = [
        ReviewExperiment(
            concept_id=cid, experiment_id=eid, slug=slug, type_key=tk, config=cfg, config_schema=sc
        )
        for cid, eid, slug, tk, cfg, sc in rows
    ]
    return sorted(found, key=lambda r: order[r.concept_id])  # stable: keeps sort_order
