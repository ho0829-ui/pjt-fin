"""Core API router for the `questions` domain (docs/ownership.md)."""

from typing import Annotated

from fastapi import APIRouter, Depends, Path, Request, Response
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncSession

from app.schemas.questions import (
    QuestionAttemptRequest,
    QuestionAttemptResponse,
    QuestionHintResponse,
)
from app.services import questions as service
from campus_common import get_client_ip, get_current_user_optional, get_session
from campus_common.models import User
from campus_common.rate_limit import RATE_LIMIT_REMAINING_HEADER
from campus_common.redis import get_redis

router = APIRouter(tags=["questions"])

BIGINT_MAX = (1 << 63) - 1  # questions.id (BIGINT) 범위를 넘으면 DB 오류(500)가 나지 않게 400

QuestionId = Annotated[int, Path(ge=1, le=BIGINT_MAX)]
HintLevel = Annotated[int, Path(ge=1, le=3)]
Session = Annotated[AsyncSession, Depends(get_session)]
OptionalUser = Annotated[User | None, Depends(get_current_user_optional)]


def redis_client() -> Redis:
    return get_redis()


RedisClient = Annotated[Redis, Depends(redis_client)]


async def _limit_anonymous(
    request: Request, response: Response, redis: Redis, user: User | None, scope: str
) -> None:
    if user is not None:
        return
    remaining = await service.limit_anonymous(redis, scope, get_client_ip(request))
    if remaining is not None:
        response.headers[RATE_LIMIT_REMAINING_HEADER] = str(remaining)


@router.post("/questions/{id}/attempts", response_model=QuestionAttemptResponse)
async def submit_question_attempt(
    id: QuestionId,
    body: QuestionAttemptRequest,
    request: Request,
    response: Response,
    session: Session,
    redis: RedisClient,
    user: OptionalUser,
) -> QuestionAttemptResponse:
    """채점 (로그인 선택). 로그인: 기록 저장 + 인증 계정은 events:attempt 발행."""
    await _limit_anonymous(request, response, redis, user, service.RATE_SCOPE_ATTEMPT)
    result = await service.submit_attempt(session, redis, question_id=id, body=body, user=user)
    return QuestionAttemptResponse(data=result)


@router.get("/questions/{id}/hints/{level}", response_model=QuestionHintResponse)
async def get_question_hint(
    id: QuestionId,
    level: HintLevel,
    request: Request,
    response: Response,
    session: Session,
    redis: RedisClient,
    user: OptionalUser,
) -> QuestionHintResponse:
    """정적 힌트 (로그인 선택)."""
    await _limit_anonymous(request, response, redis, user, service.RATE_SCOPE_HINT)
    return QuestionHintResponse(data=await service.get_hint(session, question_id=id, level=level))
