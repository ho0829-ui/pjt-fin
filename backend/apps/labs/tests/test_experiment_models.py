from __future__ import annotations

import pytest
from django.core import serializers
from django.db import IntegrityError, transaction
from django.db.models.deletion import ProtectedError

from apps.campus.models import Building, BuildingKind, BuildingStatus
from apps.labs.models import (
    Concept,
    ConceptOrigin,
    Experiment,
    ExperimentConcept,
    ExperimentStatus,
    ExperimentType,
    ExperimentTypeKey,
)


def _create_building(slug: str = "os") -> Building:
    return Building.objects.create(
        slug=slug,
        kind=BuildingKind.LAB,
        name="운영체제 연구동",
        status=BuildingStatus.OPEN,
        map_slot="lab-1",
        theme="engine_room",
        color="#F28C38",
        sort_order=1,
    )


def _create_exp_type(key: str = ExperimentTypeKey.CPU_SCHEDULER) -> ExperimentType:
    return ExperimentType.objects.create(
        key=key,
        name="CPU 스케줄러",
        config_schema={"type": "object"},
        version=1,
    )


@pytest.mark.django_db
def test_experiment_type_and_experiment_natural_keys_and_type_key_column() -> None:
    building = _create_building("os")
    exp_type = _create_exp_type(ExperimentTypeKey.CPU_SCHEDULER)

    exp = Experiment.objects.create(
        slug="cpu-scheduling",
        building=building,
        type=exp_type,
        title="CPU 스케줄링 실험실",
        config={"algorithm": "FCFS", "quantum": 2},
        misconceptions=[{"id": "m1", "text": "SJF가 항상 최선", "config": {"algorithm": "SJF"}}],
        is_flagship=True,
        difficulty=2,
        content="## 개념 소개",
        sources=[{"title": "OSTEP", "url": "https://example.com/ostep", "license": "Free"}],
        content_path="content/os/cpu-scheduling.md",
        content_hash="a" * 64,
        status=ExperimentStatus.PUBLISHED,
        sort_order=1,
    )

    assert exp_type.natural_key() == ("cpu_scheduler",)
    assert ExperimentType.objects.get_by_natural_key("cpu_scheduler").pk == "cpu_scheduler"
    assert exp.natural_key() == ("cpu-scheduling",)
    assert Experiment.objects.get_by_natural_key("cpu-scheduling").pk == exp.pk
    assert exp.type_id == "cpu_scheduler"
    assert Experiment._meta.get_field("type").db_column == "type_key"

    # Building and ExperimentType are protected while referenced by Experiment
    with pytest.raises(ProtectedError):
        building.delete()
    with pytest.raises(ProtectedError):
        exp_type.delete()


@pytest.mark.django_db
def test_experiment_constraints_unique_slug_and_difficulty_range() -> None:
    building = _create_building("os")
    exp_type = _create_exp_type(ExperimentTypeKey.PANEL)

    Experiment.objects.create(
        slug="process-thread",
        building=building,
        type=exp_type,
        title="프로세스와 스레드",
        difficulty=1,
    )

    with pytest.raises(IntegrityError), transaction.atomic():
        Experiment.objects.create(
            slug="process-thread",
            building=building,
            type=exp_type,
            title="중복 슬러그",
            difficulty=1,
        )

    with pytest.raises(IntegrityError), transaction.atomic():
        Experiment.objects.create(
            slug="bad-diff-low",
            building=building,
            type=exp_type,
            title="난이도 0",
            difficulty=0,
        )

    with pytest.raises(IntegrityError), transaction.atomic():
        Experiment.objects.create(
            slug="bad-diff-high",
            building=building,
            type=exp_type,
            title="난이도 4",
            difficulty=4,
        )


@pytest.mark.django_db
def test_experiment_concept_unique_and_natural_key_roundtrip() -> None:
    building = _create_building("os")
    exp_type = _create_exp_type(ExperimentTypeKey.CPU_SCHEDULER)
    exp = Experiment.objects.create(
        slug="cpu-scheduling",
        building=building,
        type=exp_type,
        title="CPU 스케줄링",
        difficulty=2,
        status=ExperimentStatus.PUBLISHED,
    )
    concept = Concept.objects.create(
        slug="process",
        name="프로세스",
        building=building,
        origin=ConceptOrigin.CONTENT,
    )

    link = ExperimentConcept.objects.create(experiment=exp, concept=concept)
    assert link.natural_key() == ("cpu-scheduling", "process")
    assert ExperimentConcept.objects.get_by_natural_key(*link.natural_key()).pk == link.pk

    with pytest.raises(IntegrityError), transaction.atomic():
        ExperimentConcept.objects.create(experiment=exp, concept=concept)

    # ExperimentType uses natural PK (`key`), so dump with natural foreign keys to retain `pk`,
    # while surrogate-PK models dump with both natural foreign and natural primary keys.
    type_payload = serializers.serialize("json", [exp_type], use_natural_foreign_keys=True)
    payload = serializers.serialize(
        "json",
        [building, concept, exp, link],
        use_natural_foreign_keys=True,
        use_natural_primary_keys=True,
    )

    ExperimentConcept.objects.all().delete()
    Experiment.objects.all().delete()
    Concept.objects.all().delete()
    ExperimentType.objects.all().delete()
    Building.objects.all().delete()

    for obj in serializers.deserialize("json", type_payload):
        obj.save()
    for obj in serializers.deserialize("json", payload):
        obj.save()

    assert Experiment.objects.get_by_natural_key("cpu-scheduling").type_id == "cpu_scheduler"
    assert ExperimentConcept.objects.get_by_natural_key("cpu-scheduling", "process") is not None
