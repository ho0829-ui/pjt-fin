"""DB access for the `library` domain: documents are published experiments (D44(13)).

Reads the experiment tables directly (no dependency on the `experiments` domain code).
"""

from collections.abc import Sequence
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from campus_common.models import Building, Concept, Experiment, ExperimentConcept

PUBLISHED = "published"


@dataclass(frozen=True, slots=True)
class IndexRow:
    building_slug: str
    building_name: str
    building_color: str
    slug: str
    title: str
    type_key: str
    difficulty: int
    is_flagship: bool


async def list_published_docs(session: AsyncSession) -> list[IndexRow]:
    """Published experiments with their building, buildings then experiments by sort_order."""
    rows = await session.execute(
        select(
            Building.slug,
            Building.name,
            Building.color,
            Experiment.slug,
            Experiment.title,
            Experiment.type_key,
            Experiment.difficulty,
            Experiment.is_flagship,
        )
        .join(Building, Building.id == Experiment.building_id)
        .where(Experiment.status == PUBLISHED)
        .order_by(Building.sort_order, Building.id, Experiment.sort_order, Experiment.id)
    )
    return [IndexRow(*row) for row in rows]


async def get_published_doc(session: AsyncSession, slug: str) -> tuple[Experiment, Building] | None:
    row = (
        await session.execute(
            select(Experiment, Building)
            .join(Building, Building.id == Experiment.building_id)
            .where(Experiment.slug == slug, Experiment.status == PUBLISHED)
        )
    ).first()
    return None if row is None else (row[0], row[1])


async def list_doc_concepts(session: AsyncSession, experiment_id: int) -> Sequence[Concept]:
    return (
        await session.scalars(
            select(Concept)
            .join(ExperimentConcept, ExperimentConcept.concept_id == Concept.id)
            .where(ExperimentConcept.experiment_id == experiment_id)
            .order_by(Concept.id)
        )
    ).all()
