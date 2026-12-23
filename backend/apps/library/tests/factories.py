from __future__ import annotations

from typing import Any

from apps.assistant.models import RagChunk
from apps.campus.models import Building, BuildingKind
from apps.common.time import utc_now
from apps.labs.models import (
    Concept,
    ConceptOrigin,
    Experiment,
    ExperimentConcept,
    ExperimentStatus,
    ExperimentType,
    ExperimentTypeKey,
    Video,
)

LIVE_MODEL = "test-embedding-model"


def make_building(slug: str, sort_order: int = 1, **extra: Any) -> Building:
    return Building.objects.create(
        slug=slug,
        kind=BuildingKind.LAB,
        name=f"{slug} 연구동",
        map_slot=f"slot-{slug}",
        color="#F28C38",
        sort_order=sort_order,
        **extra,
    )


def make_experiment(building: Building, slug: str, **extra: Any) -> Experiment:
    panel, _ = ExperimentType.objects.get_or_create(
        key=ExperimentTypeKey.PANEL,
        defaults={"name": "패널", "config_schema": {"type": "object"}, "version": 1},
    )
    fields: dict[str, Any] = {
        "title": f"{slug} 제목",
        "content": "## 개념 소개\n본문",
        "status": ExperimentStatus.PUBLISHED,
    }
    return Experiment.objects.create(building=building, type=panel, slug=slug, **(fields | extra))


def make_concept(slug: str, building: Building | None = None, **extra: Any) -> Concept:
    fields: dict[str, Any] = {
        "name": f"{slug} 이름",
        "summary": "요약",
        "origin": ConceptOrigin.COLLECTED,
    }
    return Concept.objects.create(slug=slug, building=building, **(fields | extra))


def link(experiment: Experiment, *concepts: Concept) -> None:
    for concept in concepts:
        ExperimentConcept.objects.create(experiment=experiment, concept=concept)


def make_video(concept: Concept, youtube_id: str) -> Video:
    return Video.objects.create(
        concept=concept,
        youtube_id=youtube_id,
        title=f"{youtube_id} 강의",
        channel="채널",
        published_at=utc_now(),
        fetched_at=utc_now(),
    )


def unit_vector(axis: int = 0) -> list[float]:
    vector = [0.0] * 1536
    vector[axis] = 1.0
    return vector


def make_doc_chunk(experiment: Experiment, heading: str, body: str, *, axis: int = 0) -> RagChunk:
    content = f"{experiment.title} — {heading}\n\n{body}"
    return RagChunk.objects.create(
        experiment=experiment,
        heading=heading,
        content=content,
        embedding=unit_vector(axis),
        embed_model=LIVE_MODEL,
        content_hash=f"{experiment.slug}:{heading}",
    )


def make_concept_chunk(concept: Concept, *, axis: int = 0, **extra: Any) -> RagChunk:
    fields: dict[str, Any] = {
        "source_url": f"https://ko.wikipedia.org/wiki/{concept.slug}",
        "license": "CC BY-SA 4.0",
    }
    return RagChunk.objects.create(
        concept=concept,
        heading=concept.name,
        content=f"{concept.name}\n\n{concept.summary}",
        embedding=unit_vector(axis),
        embed_model=LIVE_MODEL,
        content_hash=concept.slug,
        **(fields | extra),
    )
