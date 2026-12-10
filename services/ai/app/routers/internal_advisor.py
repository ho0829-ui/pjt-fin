"""``POST /ai/v1/internal/advisor/run`` — 지도교수 (Worker → AI, ``X-Internal-Token``, D30).

- 200 ``completed`` / ``skipped`` + ``reason`` / ``failed`` (permanent) → the Worker ACKs
- 400 malformed request, ``trigger=attempt`` without ``attempt_id``, unknown attempt → DLQ
- 403 token → the Worker retries (configuration problem)
- 503 ``AI_UNAVAILABLE``: LLM down, timeout, live settings missing, DB or Redis errors →
  the Worker retries (D45 M7)

Logs carry counts only (no user text, no generated text).
"""

from __future__ import annotations

import logging
import time

from fastapi import APIRouter, Depends
from redis.exceptions import RedisError
from sqlalchemy.exc import SQLAlchemyError

from app.advisor import service
from app.advisor.schemas import AdvisorRunRequest, AdvisorRunResponse
from app.llm.client import LLMUnavailableError
from campus_common.auth import require_internal_token
from campus_common.config import get_settings
from campus_common.redis import get_redis

logger = logging.getLogger(__name__)

router = APIRouter(
    prefix="/internal",
    tags=["internal"],
    dependencies=[Depends(require_internal_token)],
)


@router.post("/advisor/run", response_model=AdvisorRunResponse)
async def run_advisor(body: AdvisorRunRequest) -> AdvisorRunResponse:
    started = time.perf_counter()
    try:
        result = await service.run_advisor(body, settings=get_settings(), redis=get_redis())
    except (SQLAlchemyError, RedisError, OSError) as exc:
        # OSError covers connection refusals and TimeoutError. Type name only: driver
        # messages can carry SQL parameters.
        logger.warning(
            "advisor run trigger=%s result=unavailable error=%s", body.trigger, type(exc).__name__
        )
        raise LLMUnavailableError("지금 지도교수를 실행할 수 없어요.") from None
    except LLMUnavailableError:
        logger.warning("advisor run trigger=%s result=unavailable error=llm", body.trigger)
        raise
    logger.info(
        "advisor run trigger=%s result=%s reason=%s agent_run_id=%s assignments=%d "
        "reviews_updated=%d tokens=%d latency_ms=%d",
        body.trigger,
        result.status,
        result.reason or "-",
        result.agent_run_id if result.agent_run_id is not None else "-",
        len(result.assignment_ids),
        result.reviews_updated,
        result.tokens,
        round((time.perf_counter() - started) * 1000),
    )
    return AdvisorRunResponse(data=result)
