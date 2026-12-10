"""Core API router for the `control_room` domain (S24): public metrics + demo cache switch."""

from typing import Annotated

from fastapi import APIRouter, Depends, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.schemas.control_room import (
    CacheToggleRequest,
    CacheToggleResponse,
    ControlRoomMetricsResponse,
)
from app.services import control_room as service
from campus_common import AppError, ErrorCode, get_session, get_settings
from campus_common.auth import require_admin
from campus_common.models.auth import User
from campus_common.redis import get_redis

router = APIRouter(tags=["control_room"])

DEMO_ONLY_MESSAGE = "시연 환경에서만 캐시를 끌 수 있어요."


async def require_demo_admin(user: Annotated[User, Depends(require_admin)]) -> User:
    """인증(401) → admin(403 FORBIDDEN) → 시연 환경(403 FORBIDDEN `reason=demo_only`)."""
    if not get_settings().control_room_demo:
        raise AppError(ErrorCode.FORBIDDEN, 403, DEMO_ONLY_MESSAGE, details={"reason": "demo_only"})
    return user


@router.get("/control-room/metrics", response_model=ControlRoomMetricsResponse)
async def get_control_room_metrics(
    response: Response,
    session: Annotated[AsyncSession, Depends(get_session)],
) -> ControlRoomMetricsResponse:
    """관제실 요약 지표 (공개, 서버 5초 캐시)."""
    data = await service.get_metrics(session, get_redis(), get_settings())
    response.headers["Cache-Control"] = service.METRICS_CACHE_CONTROL
    return ControlRoomMetricsResponse(data=data)


@router.post("/control-room/cache-toggle", response_model=CacheToggleResponse)
async def toggle_control_room_cache(
    body: CacheToggleRequest,
    _admin: Annotated[User, Depends(require_demo_admin)],
) -> CacheToggleResponse:
    """응답 캐시 끄기·켜기 (admin + `CONTROL_ROOM_DEMO=1`)."""
    data = await service.toggle_cache(
        get_redis(), enabled=body.cache_enabled, duration_sec=body.duration_sec
    )
    return CacheToggleResponse(data=data)
