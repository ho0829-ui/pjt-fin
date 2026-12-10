"""Core API router for the `me` domain (docs/ownership.md)."""

from typing import Annotated

from fastapi import APIRouter, Depends, Response
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncSession

from app.schemas.me import Me, MeResponse, UpdateMeRequest
from app.security.web import clear_refresh_cookie
from app.services import me as me_service
from campus_common import get_current_user, get_session
from campus_common.models import User
from campus_common.redis import get_redis

router = APIRouter(tags=["me"])

CurrentUser = Annotated[User, Depends(get_current_user)]
SessionDep = Annotated[AsyncSession, Depends(get_session)]
RedisDep = Annotated[Redis, Depends(get_redis)]


@router.get("/me", response_model=MeResponse)
async def get_me(user: CurrentUser) -> MeResponse:
    return MeResponse(data=Me.from_user(user))


@router.patch("/me", response_model=MeResponse)
async def update_me(body: UpdateMeRequest, user: CurrentUser, session: SessionDep) -> MeResponse:
    updated = await me_service.update_nickname(session, user, body.nickname)
    return MeResponse(data=Me.from_user(updated))


@router.delete("/me", status_code=204, response_class=Response)
async def delete_me(user: CurrentUser, session: SessionDep, redis: RedisDep) -> Response:
    await me_service.delete_me(session, redis, user)
    response = Response(status_code=204)
    clear_refresh_cookie(response)
    return response
