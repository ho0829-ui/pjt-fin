"""``GET /me/usage``: today's TA usage (KST service date) and AI mode (T2)."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends

from app.deps import require_ai_login
from app.guard import quota
from app.ta.schemas import MyAiUsage, MyAiUsageResponse
from campus_common.config import get_settings
from campus_common.models.auth import User
from campus_common.redis import get_redis

router = APIRouter(prefix="/me", tags=["usage"])


@router.get("/usage", response_model=MyAiUsageResponse)
async def get_my_ai_usage(user: Annotated[User, Depends(require_ai_login)]) -> MyAiUsageResponse:
    settings = get_settings()
    redis = get_redis()
    day = quota.today()
    used = await quota.daily_used(redis, user.id, day)
    limit = max(0, settings.ai_user_daily_limit)
    return MyAiUsageResponse(
        data=MyAiUsage(
            service_date=day,
            used_today=used,
            daily_limit=limit,
            remaining=max(0, limit - used),
            ai_mode=settings.llm_mode,
            budget_exceeded=await quota.budget_exceeded(redis, settings, day),
        )
    )
