"""DB access for the TA: experiments, static quiz hints, ``ta_messages``."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any
from uuid import UUID

from sqlalchemy import func, insert, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.prompts.ta import HISTORY_MAX_MESSAGES, HistoryItem
from campus_common.models.ai import TaMessage
from campus_common.models.campus import Experiment
from campus_common.models.quizzes import Question

PUBLISHED = "published"
CONVERSATION_MAX_MESSAGES = 200


@dataclass(frozen=True, slots=True)
class ExperimentInfo:
    id: int
    slug: str
    title: str
    building_id: int
    type_key: str
    config: dict[str, Any]


@dataclass(frozen=True, slots=True)
class QuizHint:
    hints: list[str]
    explanation: str


@dataclass(frozen=True, slots=True)
class StoredMessage:
    id: int
    role: str
    content: str
    hint_level: int | None
    cache_hit: bool
    created_at: Any
    experiment_id: int | None


async def get_published_experiment(session: AsyncSession, slug: str) -> ExperimentInfo | None:
    row = (
        await session.execute(
            select(
                Experiment.id,
                Experiment.slug,
                Experiment.title,
                Experiment.building_id,
                Experiment.type_key,
                Experiment.config,
            ).where(Experiment.slug == slug, Experiment.status == PUBLISHED)
        )
    ).first()
    if row is None:
        return None
    return ExperimentInfo(
        id=row.id,
        slug=row.slug,
        title=row.title,
        building_id=row.building_id,
        type_key=row.type_key,
        config=dict(row.config),
    )


async def pick_quiz(session: AsyncSession, experiment_id: int, message: str) -> QuizHint | None:
    """The experiment's content quiz closest to the question (trigram), ties by key.

    Its ``hints`` feed the mock answer and the ``fallback_hint`` (06-ai.md §0·§4)."""
    row = (
        await session.execute(
            select(Question.hints, Question.explanation)
            .where(Question.experiment_id == experiment_id, Question.source == "content")
            .order_by(func.similarity(Question.body, message).desc(), Question.key)
            .limit(1)
        )
    ).first()
    if row is None:
        return None
    hints = [h for h in (row.hints or []) if isinstance(h, str)]
    return QuizHint(hints=hints, explanation=row.explanation)


async def conversation_experiment(
    session: AsyncSession, conversation_id: UUID, user_id: int
) -> tuple[bool, int | None]:
    """(exists for this user, experiment id of its first message)."""
    row = (
        await session.execute(
            select(TaMessage.experiment_id)
            .where(TaMessage.conversation_id == conversation_id, TaMessage.user_id == user_id)
            .order_by(TaMessage.created_at, TaMessage.id)
            .limit(1)
        )
    ).first()
    if row is None:
        return False, None
    return True, row.experiment_id


async def load_history(
    session: AsyncSession, conversation_id: UUID, user_id: int
) -> list[HistoryItem]:
    rows = (
        await session.execute(
            select(TaMessage.role, TaMessage.content)
            .where(TaMessage.conversation_id == conversation_id, TaMessage.user_id == user_id)
            .order_by(TaMessage.created_at.desc(), TaMessage.id.desc())
            .limit(HISTORY_MAX_MESSAGES)
        )
    ).all()
    return [
        HistoryItem(role="assistant" if r.role == "assistant" else "user", content=r.content)
        for r in reversed(rows)
    ]


async def insert_message(
    session: AsyncSession,
    *,
    user_id: int,
    experiment_id: int | None,
    conversation_id: UUID,
    role: str,
    content: str,
    hint_level: int,
    tokens_in: int = 0,
    tokens_out: int = 0,
    cache_hit: bool = False,
    latency_ms: int | None = None,
) -> None:
    await session.execute(
        insert(TaMessage).values(
            user_id=user_id,
            experiment_id=experiment_id,
            conversation_id=conversation_id,
            role=role,
            content=content,
            hint_level=hint_level,
            tokens_in=tokens_in,
            tokens_out=tokens_out,
            cache_hit=cache_hit,
            latency_ms=latency_ms,
        )
    )


async def conversation_messages(
    session: AsyncSession, conversation_id: UUID, user_id: int
) -> tuple[list[StoredMessage], str | None]:
    """The latest ``CONVERSATION_MAX_MESSAGES`` messages (oldest first) and the slug."""
    rows = (
        await session.execute(
            select(
                TaMessage.id,
                TaMessage.role,
                TaMessage.content,
                TaMessage.hint_level,
                TaMessage.cache_hit,
                TaMessage.created_at,
                TaMessage.experiment_id,
            )
            .where(TaMessage.conversation_id == conversation_id, TaMessage.user_id == user_id)
            .order_by(TaMessage.created_at.desc(), TaMessage.id.desc())
            .limit(CONVERSATION_MAX_MESSAGES)
        )
    ).all()
    messages = [
        StoredMessage(
            id=r.id,
            role=r.role,
            content=r.content,
            hint_level=r.hint_level,
            cache_hit=r.cache_hit,
            created_at=r.created_at,
            experiment_id=r.experiment_id,
        )
        for r in reversed(rows)
    ]
    slug: str | None = None
    experiment_id = messages[0].experiment_id if messages else None
    if experiment_id is not None:
        slug = (
            await session.execute(select(Experiment.slug).where(Experiment.id == experiment_id))
        ).scalar_one_or_none()
    return messages, slug
