"""Core API router for the `content_admin` domain (A3, admin only)."""

from typing import Annotated

from fastapi import APIRouter, Body, Depends, status

from app.schemas.content_admin import (
    ContentSyncAcceptedResponse,
    ContentSyncRequest,
    ContentSyncStatusResponse,
)
from app.services import content_admin as service
from campus_common.auth import require_admin
from campus_common.redis import get_redis

router = APIRouter(tags=["content_admin"], dependencies=[Depends(require_admin)])


@router.get("/admin/content/sync", response_model=ContentSyncStatusResponse)
async def get_content_sync_status() -> ContentSyncStatusResponse:
    """동기화 상태: 대기 수, 마지막 결과(`content:sync:last`), 최근 실패 10건 (admin)."""
    return ContentSyncStatusResponse(data=await service.get_status(get_redis()))


@router.post(
    "/admin/content/sync",
    response_model=ContentSyncAcceptedResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
async def request_content_sync(
    body: Annotated[ContentSyncRequest | None, Body()] = None,
) -> ContentSyncAcceptedResponse:
    """콘텐츠 파이프라인 수동 실행 → `events:content` (admin, 202)."""
    request = body or ContentSyncRequest()
    data = await service.request_sync(get_redis(), only=request.only, force=request.force)
    return ContentSyncAcceptedResponse(data=data)
