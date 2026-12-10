"""Core API router for the `advisor` domain (docs/ownership.md): `/advisor/*` (T1·T3·S13).

Login required; email verification is not (reads are not AI calls, D32).
"""

from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.schemas.advisor import (
    AdvisorAssignmentDetailResponse,
    AdvisorAssignmentListResponse,
    AdvisorAssignmentResponse,
    AssignmentStatus,
    TodayReviewsResponse,
)
from app.services import advisor as service
from campus_common import get_current_user, get_session
from campus_common.models import User

router = APIRouter(prefix="/advisor", tags=["advisor"])

Session = Annotated[AsyncSession, Depends(get_session)]
CurrentUser = Annotated[User, Depends(get_current_user)]
AssignmentId = Annotated[int, Path(ge=1, le=(1 << 63) - 1)]


@router.get("/assignments", response_model=AdvisorAssignmentListResponse)
async def list_assignments(
    user: CurrentUser,
    session: Session,
    status: Annotated[AssignmentStatus | None, Query()] = None,
    cursor: Annotated[str | None, Query(min_length=1, max_length=512)] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
) -> AdvisorAssignmentListResponse:
    """내 과제 (최신순, 커서). T1 홈은 `status=assigned&limit=3`."""
    return await service.list_assignments(
        session, user.id, status=status, cursor=cursor, limit=limit
    )


@router.get("/assignments/{assignment_id}", response_model=AdvisorAssignmentDetailResponse)
async def get_assignment(
    assignment_id: AssignmentId, user: CurrentUser, session: Session
) -> AdvisorAssignmentDetailResponse:
    """과제 상세 + `simulator_config` + 확인 문제(최대 5, 정답 제외). 남의 과제·없는 id는 404."""
    return AdvisorAssignmentDetailResponse(
        data=await service.get_assignment(session, user.id, assignment_id)
    )


@router.post("/assignments/{assignment_id}/complete", response_model=AdvisorAssignmentResponse)
async def complete_assignment(
    assignment_id: AssignmentId, user: CurrentUser, session: Session
) -> AdvisorAssignmentResponse:
    """`assigned`·`expired` → `done`. 이미 `done`이면 그대로 200 (멱등)."""
    return AdvisorAssignmentResponse(
        data=await service.complete_assignment(session, user.id, assignment_id)
    )


@router.get("/reviews/today", response_model=TodayReviewsResponse)
async def get_today_reviews(user: CurrentUser, session: Session) -> TodayReviewsResponse:
    """오늘(KST) 복습할 개념 최대 100개 + `total`."""
    return TodayReviewsResponse(data=await service.today_reviews(session, user.id))
