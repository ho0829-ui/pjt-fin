"""Core API router for the `golden_bell` domain (docs/ownership.md).

Public: ``/golden-bell/events*`` (join and results accept an access JWT or a guest token).
Admin: ``/admin/golden-bell/*`` (``role=admin``), including the progression API.
"""

from typing import Annotated

from fastapi import APIRouter, Body, Depends, Header, Path, Query
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncSession

from app.schemas.golden_bell import (
    GbAdminEventListData,
    GbAdminEventListResponse,
    GbAdminEventResponse,
    GbCreateEventRequest,
    GbEventListData,
    GbEventListResponse,
    GbEventResponse,
    GbEventStatus,
    GbJoinRequest,
    GbJoinResponse,
    GbLiveStateResponse,
    GbQuestionPoolData,
    GbQuestionPoolResponse,
    GbResultsResponse,
    PaginationMeta,
)
from app.services import golden_bell as service
from campus_common import AppError, ErrorCode, get_session, require_admin
from campus_common.models import User
from campus_common.redis import get_redis

router = APIRouter(tags=["golden_bell"])

EventId = Annotated[int, Path(ge=1, le=2**63 - 1)]
Session = Annotated[AsyncSession, Depends(get_session)]
RedisDep = Annotated[Redis, Depends(get_redis)]
Admin = Annotated[User, Depends(require_admin)]
Authorization = Annotated[str | None, Header()]
Cursor = Annotated[str | None, Query(min_length=1, max_length=512)]
Limit = Annotated[int, Query(ge=1, le=100)]
BuildingSlug = Annotated[str | None, Query(pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$", max_length=64)]


# --- public ---------------------------------------------------------------------------------


@router.get("/golden-bell/events", response_model=GbEventListResponse)
async def list_events(session: Session) -> GbEventListResponse:
    """예정·진행 중 회차 (live 먼저, 최대 20)."""
    return GbEventListResponse(data=GbEventListData(events=await service.list_open_events(session)))


@router.get("/golden-bell/events/{id}", response_model=GbEventResponse)
async def get_event(id: EventId, session: Session) -> GbEventResponse:
    return GbEventResponse(data=await service.get_event(session, id))


@router.post("/golden-bell/events/{id}/join", response_model=GbJoinResponse)
async def join_event(
    id: EventId,
    session: Session,
    redis: RedisDep,
    authorization: Authorization = None,
    body: Annotated[GbJoinRequest | None, Body()] = None,
) -> GbJoinResponse:
    """참가 등록 → ws_ticket. 로그인 또는 게스트(`Bearer <guest_token>`), 멱등."""
    principal = await service.resolve_principal(
        authorization, session, redis, expired_guest_is_anonymous=False
    )
    if principal is None:
        raise AppError(ErrorCode.AUTH_REQUIRED, 401, service.MSG_AUTH)
    mode = body.mode if body is not None else "player"
    return GbJoinResponse(data=await service.join(session, redis, id, principal, mode))


@router.get("/golden-bell/events/{id}/results", response_model=GbResultsResponse)
async def get_results(
    id: EventId,
    session: Session,
    redis: RedisDep,
    authorization: Authorization = None,
    cursor: Cursor = None,
    limit: Limit = 20,
) -> GbResultsResponse:
    """최종 순위 (Worker 확정 후). 선택 인증 → `me`, 만료 게스트 토큰은 비인증."""
    principal = await service.resolve_principal(
        authorization, session, redis, expired_guest_is_anonymous=True
    )
    data, next_cursor = await service.results(session, id, principal, cursor=cursor, limit=limit)
    return GbResultsResponse(data=data, meta=PaginationMeta(next_cursor=next_cursor))


# --- admin ----------------------------------------------------------------------------------


@router.get("/admin/golden-bell/events", response_model=GbAdminEventListResponse)
async def admin_list_events(
    _admin: Admin,
    session: Session,
    status: Annotated[GbEventStatus | None, Query()] = None,
    cursor: Cursor = None,
    limit: Limit = 20,
) -> GbAdminEventListResponse:
    events, next_cursor = await service.admin_list_events(
        session, status=status, cursor=cursor, limit=limit
    )
    return GbAdminEventListResponse(
        data=GbAdminEventListData(events=events), meta=PaginationMeta(next_cursor=next_cursor)
    )


@router.post("/admin/golden-bell/events", status_code=201, response_model=GbAdminEventResponse)
async def admin_create_event(
    _admin: Admin, body: GbCreateEventRequest, session: Session, redis: RedisDep
) -> GbAdminEventResponse:
    return GbAdminEventResponse(data=await service.admin_create_event(session, redis, body))


@router.get("/admin/golden-bell/events/{id}", response_model=GbAdminEventResponse)
async def admin_get_event(
    _admin: Admin,
    id: EventId,
    session: Session,
    redis: RedisDep,
) -> GbAdminEventResponse:
    return GbAdminEventResponse(data=await service.admin_get_event(session, redis, id))


@router.get("/admin/golden-bell/questions", response_model=GbQuestionPoolResponse)
async def admin_question_pool(
    _admin: Admin,
    session: Session,
    building_slug: BuildingSlug = None,
    cursor: Cursor = None,
    limit: Limit = 20,
) -> GbQuestionPoolResponse:
    questions, next_cursor = await service.admin_question_pool(
        session, building_slug=building_slug, cursor=cursor, limit=limit
    )
    return GbQuestionPoolResponse(
        data=GbQuestionPoolData(questions=questions), meta=PaginationMeta(next_cursor=next_cursor)
    )


@router.post("/admin/golden-bell/events/{id}/start", response_model=GbLiveStateResponse)
async def admin_start(
    _admin: Admin,
    id: EventId,
    session: Session,
    redis: RedisDep,
) -> GbLiveStateResponse:
    return GbLiveStateResponse(data=await service.start(session, redis, id))


@router.post("/admin/golden-bell/events/{id}/next", response_model=GbLiveStateResponse)
async def admin_next(
    _admin: Admin,
    id: EventId,
    session: Session,
    redis: RedisDep,
) -> GbLiveStateResponse:
    return GbLiveStateResponse(data=await service.next_question(session, redis, id))


@router.post("/admin/golden-bell/events/{id}/reveal", response_model=GbLiveStateResponse)
async def admin_reveal(
    _admin: Admin,
    id: EventId,
    session: Session,
    redis: RedisDep,
) -> GbLiveStateResponse:
    return GbLiveStateResponse(data=await service.reveal(session, redis, id))


@router.post("/admin/golden-bell/events/{id}/end", response_model=GbLiveStateResponse)
async def admin_end(
    _admin: Admin,
    id: EventId,
    session: Session,
    redis: RedisDep,
) -> GbLiveStateResponse:
    return GbLiveStateResponse(data=await service.end(session, redis, id))
