"""Business logic for the `experiments` domain."""

from sqlalchemy.ext.asyncio import AsyncSession

from app.repositories import experiments as repo
from app.schemas.experiments import (
    ConceptSummary,
    ExperimentDetail,
    ExperimentQuestionsData,
    QuestionItem,
)
from campus_common import AppError, ErrorCode
from campus_common.models import Experiment


async def _get_experiment_or_404(session: AsyncSession, slug: str) -> tuple[Experiment, str]:
    found = await repo.get_published_experiment(session, slug)
    if found is None:
        raise AppError(ErrorCode.NOT_FOUND, 404, "실험을 찾을 수 없어요.")
    return found


async def get_experiment_detail(session: AsyncSession, slug: str) -> ExperimentDetail:
    experiment, building_slug = await _get_experiment_or_404(session, slug)
    concepts = await repo.list_experiment_concepts(session, experiment.id)
    return ExperimentDetail(
        id=experiment.id,
        slug=experiment.slug,
        building_slug=building_slug,
        title=experiment.title,
        is_flagship=experiment.is_flagship,
        difficulty=experiment.difficulty,
        content=await repo.get_experiment_body(experiment),
        concepts=[ConceptSummary(id=c.id, slug=c.slug, name=c.name) for c in concepts],
        type_key=experiment.type_key,  # type: ignore[arg-type]  # FK → experiment_types.key
        config=experiment.config,
    )


async def get_experiment_questions(session: AsyncSession, slug: str) -> ExperimentQuestionsData:
    experiment, _ = await _get_experiment_or_404(session, slug)
    questions = await repo.list_questions(session, experiment.id)
    return ExperimentQuestionsData(
        questions=[
            QuestionItem(id=q.id, key=q.key, kind=q.kind, body=q.body, choices=q.choices)  # type: ignore[arg-type]
            for q in questions
        ]
    )
