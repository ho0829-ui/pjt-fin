"""Business logic for the `questions` domain: 채점·힌트·비로그인 요청 수 제한."""

import logging
import os
from dataclasses import dataclass
from typing import Any

from redis.asyncio import Redis
from redis.exceptions import RedisError
from sqlalchemy.ext.asyncio import AsyncSession

from app.repositories import questions as repo
from app.schemas.questions import QuestionAttemptRequest, QuestionAttemptResult, QuestionHint
from campus_common import AppError, ErrorCode, utc_now
from campus_common.models import Question, User
from campus_common.redis import STREAM_EVENTS_ATTEMPT, rate_limit_key

logger = logging.getLogger(__name__)

# 비로그인 채점·힌트: IP당 1분 N회 (D37, 기본 30). 공용 헬퍼는 F-AUTH에서 common 으로 옮겨진다
ANON_RATE_LIMIT_ENV = "QUIZ_ANON_RATE_LIMIT_PER_MIN"
DEFAULT_ANON_RATE_LIMIT = 30
ANON_RATE_WINDOW_SEC = 60


def anon_rate_limit() -> int:
    raw = os.environ.get(ANON_RATE_LIMIT_ENV, "")
    return int(raw) if raw.isdigit() and int(raw) > 0 else DEFAULT_ANON_RATE_LIMIT


RATE_SCOPE_ATTEMPT = "quiz-attempt"
RATE_SCOPE_HINT = "quiz-hint"


@dataclass(frozen=True)
class RateLimitStatus:
    remaining: int


async def check_anon_rate_limit(redis: Redis, scope: str, ip: str) -> RateLimitStatus:
    """고정 1분 창 카운터 (`rl:{scope}:{ip}`). 넘으면 429 RATE_LIMITED.

    AppError 는 헤더를 실을 수 없어 Retry-After 는 details.retry_after_sec 로 준다 (변경 요청).
    """
    key = rate_limit_key(scope, ip)
    async with redis.pipeline(transaction=True) as pipe:
        pipe.incr(key)
        pipe.expire(key, ANON_RATE_WINDOW_SEC, nx=True)
        pipe.ttl(key)
        count, _, ttl = await pipe.execute()
    limit = anon_rate_limit()
    if count > limit:
        raise AppError(
            ErrorCode.RATE_LIMITED,
            429,
            "요청이 너무 많아요. 잠시 후 다시 시도해 주세요.",
            {"retry_after_sec": max(int(ttl), 1)},
        )
    return RateLimitStatus(remaining=limit - int(count))


async def _get_question_or_404(session: AsyncSession, question_id: int) -> Question:
    question = await repo.get_published_question(session, question_id)
    if question is None:
        raise AppError(ErrorCode.NOT_FOUND, 404, "퀴즈를 찾을 수 없어요.")
    return question


def _validate_answer_shape(question: Question, answer: Any) -> None:
    """ox 는 boolean, predict·choice 는 선택지 중 하나여야 한다."""
    if question.kind == "ox":
        ok = isinstance(answer, bool)
    else:
        ok = isinstance(answer, str) and (question.choices is None or answer in question.choices)
    if not ok:
        raise AppError(
            ErrorCode.VALIDATION_FAILED,
            400,
            "답안 형식이 문제와 맞지 않아요.",
            {"kind": question.kind},
        )


def _is_correct(answer: Any, expected: Any) -> bool:
    # True == 1 같은 타입 섞임을 막는다
    return type(answer) is type(expected) and answer == expected


async def _publish_attempt_event(redis: Redis, fields: dict[str, str]) -> None:
    """지도교수 분석 트리거. 실패해도 채점 응답은 막지 않는다 (기록은 이미 저장됨)."""
    try:
        await redis.xadd(STREAM_EVENTS_ATTEMPT, fields)  # type: ignore[arg-type]
    except RedisError:
        logger.warning("events:attempt publish failed", extra={"attempt_id": fields["attempt_id"]})


async def submit_attempt(
    session: AsyncSession,
    redis: Redis,
    *,
    question_id: int,
    body: QuestionAttemptRequest,
    user: User | None,
) -> QuestionAttemptResult:
    question = await _get_question_or_404(session, question_id)
    _validate_answer_shape(question, body.answer)
    is_correct = _is_correct(body.answer, question.answer)

    if user is None:
        return QuestionAttemptResult(
            attempt_id=None,
            saved=False,
            question_id=question.id,
            is_correct=is_correct,
            correct_answer=question.answer,
            explanation=question.explanation,
            created_at=utc_now(),
        )

    attempt = await repo.add_attempt(
        session,
        user_id=user.id,
        question_id=question.id,
        context=body.context,
        answer=body.answer,
        is_correct=is_correct,
        hint_level=body.hint_level,
        elapsed_ms=body.elapsed_ms,
    )
    if body.context == "experiment":  # 진행 점수는 실험 맥락 풀이만 센다 (D36-4)
        await repo.refresh_progress_scores(
            session, user_id=user.id, experiment_id=question.experiment_id
        )
    await session.commit()

    if user.email_verified_at is not None:
        await _publish_attempt_event(
            redis,
            {
                "attempt_id": str(attempt.id),
                "user_id": str(user.id),
                "question_id": str(question.id),
                "is_correct": "1" if is_correct else "0",
                "context": body.context,
            },
        )

    return QuestionAttemptResult(
        attempt_id=attempt.id,
        saved=True,
        question_id=question.id,
        is_correct=is_correct,
        correct_answer=question.answer,
        explanation=question.explanation,
        created_at=attempt.created_at,
    )


async def get_hint(session: AsyncSession, *, question_id: int, level: int) -> QuestionHint:
    """정적 힌트. 열람 기록은 따로 저장하지 않는다 (제출 시 hint_level 로 대신 — 변경 요청)."""
    question = await _get_question_or_404(session, question_id)
    max_level = len(question.hints)
    if level > max_level:
        raise AppError(ErrorCode.NOT_FOUND, 404, "해당 단계의 힌트가 없어요.")
    return QuestionHint(
        question_id=question.id,
        level=level,
        hint=question.hints[level - 1],
        max_level=max_level,
        has_next=level < max_level,
    )
