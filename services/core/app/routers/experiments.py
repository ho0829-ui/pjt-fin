"""Core API router for the `experiments` domain (docs/ownership.md)."""

from typing import Annotated

from fastapi import APIRouter, Depends, Path
from sqlalchemy.ext.asyncio import AsyncSession

from app.schemas.experiments import ExperimentDetailResponse, ExperimentQuestionsResponse
from app.services import experiments as service
from campus_common import get_session

router = APIRouter(tags=["experiments"])

Slug = Annotated[str, Path(pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$", max_length=100)]
Session = Annotated[AsyncSession, Depends(get_session)]


@router.get("/experiments/{slug}", response_model=ExperimentDetailResponse)
async def get_experiment_detail(slug: Slug, session: Session) -> ExperimentDetailResponse:
    """실험 상세 (공개). 퀴즈는 /questions, 이어하기는 /progress 로 따로 조회한다."""
    return ExperimentDetailResponse(data=await service.get_experiment_detail(session, slug))


@router.get("/experiments/{slug}/questions", response_model=ExperimentQuestionsResponse)
async def get_experiment_questions(slug: Slug, session: Session) -> ExperimentQuestionsResponse:
    """실험 퀴즈 목록 (공개). 정답·해설·힌트·오개념 키는 내려보내지 않는다."""
    return ExperimentQuestionsResponse(data=await service.get_experiment_questions(session, slug))
