"""DB access for the `questions` domain."""

from typing import Any

from sqlalchemy import distinct, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.repositories.experiments import PUBLISHED
from campus_common.models import Experiment, ExperimentProgress, Question, QuizAttempt


async def get_published_question(session: AsyncSession, question_id: int) -> Question | None:
    """공개(`published`) 실험에 속한 퀴즈. 초안 실험의 퀴즈는 없는 것으로 본다."""
    return await session.scalar(
        select(Question)
        .join(Experiment, Experiment.id == Question.experiment_id)
        .where(Question.id == question_id, Experiment.status == PUBLISHED)
    )


async def add_attempt(
    session: AsyncSession,
    *,
    user_id: int,
    question_id: int,
    context: str,
    answer: Any,
    is_correct: bool,
    hint_level: int,
    elapsed_ms: int | None,
) -> QuizAttempt:
    attempt = QuizAttempt(
        user_id=user_id,
        question_id=question_id,
        context=context,
        answer=answer,
        is_correct=is_correct,
        hint_level=hint_level,
        elapsed_ms=elapsed_ms,
    )
    session.add(attempt)
    await session.flush()
    await session.refresh(attempt, ["created_at"])
    return attempt


def _round_half_up_percent(part: int, total: int) -> int:
    return (200 * part + total) // (2 * total)


async def refresh_progress_scores(
    session: AsyncSession, *, user_id: int, experiment_id: int
) -> None:
    """experiment_progress 의 best_score·attempts 를 풀이 기록에서 다시 계산해 저장한다.

    03-database.md §5 (D36-4): 두 값 모두 `context = experiment` 풀이만 센다.
    - best_score = round(100 × 맞힌 적 있는 서로 다른 퀴즈 수 ÷ 퀴즈 수)
      퀴즈가 0개이거나 그 실험의 퀴즈를 푼 적이 없으면 NULL
    - attempts   = 그 실험의 퀴즈 제출 횟수
    행이 없으면 in_progress 로 만들고, 있으면 status 는 건드리지 않는다 (뒤로 가지 않음).
    """
    in_experiment = (QuizAttempt.question_id == Question.id) & (
        Question.experiment_id == experiment_id
    )
    total = await session.scalar(
        select(func.count()).select_from(Question).where(Question.experiment_id == experiment_id)
    )
    correct_distinct, experiment_attempts = (
        await session.execute(
            select(
                func.count(distinct(QuizAttempt.question_id)).filter(QuizAttempt.is_correct),
                func.count(),
            )
            .select_from(QuizAttempt)
            .join(Question, in_experiment)
            .where(QuizAttempt.user_id == user_id, QuizAttempt.context == "experiment")
        )
    ).one()
    best_score = (
        None
        if experiment_attempts == 0 or not total
        else _round_half_up_percent(correct_distinct, total)
    )

    stmt = insert(ExperimentProgress).values(
        user_id=user_id,
        experiment_id=experiment_id,
        status="in_progress",
        best_score=best_score,
        attempts=experiment_attempts,
    )
    await session.execute(
        stmt.on_conflict_do_update(
            index_elements=[ExperimentProgress.user_id, ExperimentProgress.experiment_id],
            set_={
                "best_score": stmt.excluded.best_score,
                "attempts": stmt.excluded.attempts,
                "updated_at": func.now(),
            },
        )
    )
