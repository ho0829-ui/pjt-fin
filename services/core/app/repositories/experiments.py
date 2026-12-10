"""DB access for the `experiments` domain."""

from collections.abc import Sequence

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from campus_common.models import Building, Concept, Experiment, ExperimentConcept, Question

PUBLISHED = "published"


async def get_published_experiment(
    session: AsyncSession, slug: str
) -> tuple[Experiment, str] | None:
    """공개(`published`) 실험과 소속 연구동 slug. 초안(draft)은 없는 것으로 본다."""
    row = (
        await session.execute(
            select(Experiment, Building.slug)
            .join(Building, Building.id == Experiment.building_id)
            .where(Experiment.slug == slug, Experiment.status == PUBLISHED)
        )
    ).first()
    return None if row is None else (row[0], row[1])


async def list_experiment_concepts(session: AsyncSession, experiment_id: int) -> Sequence[Concept]:
    return (
        await session.scalars(
            select(Concept)
            .join(ExperimentConcept, ExperimentConcept.concept_id == Concept.id)
            .where(ExperimentConcept.experiment_id == experiment_id)
            .order_by(Concept.id)
        )
    ).all()


async def get_experiment_body(experiment: Experiment) -> str:
    """실험 본문(Markdown).

    experiments 테이블에 본문 컬럼이 아직 없다 (content_path·content_hash 만 있음).
    컬럼 추가를 변경 요청으로 남겼고, 그 전까지는 빈 문자열을 돌려준다.
    컬럼이 생기면 이 함수만 바꾼다.
    """
    del experiment
    return ""


async def list_questions(session: AsyncSession, experiment_id: int) -> Sequence[Question]:
    return (
        await session.scalars(
            select(Question).where(Question.experiment_id == experiment_id).order_by(Question.id)
        )
    ).all()
