from __future__ import annotations

from datetime import UTC, datetime

import pytest
from django.core import serializers
from django.db import IntegrityError, transaction
from django.db.models.deletion import ProtectedError

from apps.campus.models import Building, BuildingKind, BuildingStatus
from apps.labs.models import (
    Concept,
    ConceptOrigin,
    ConceptPrerequisite,
    ConceptSource,
    SourceLanguage,
    Video,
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


@pytest.mark.django_db
def test_concept_natural_key_and_nullable_building() -> None:
    building = _create_building("os")
    lab_concept = Concept.objects.create(
        slug="process",
        name="프로세스",
        summary="실행 중인 프로그램 인스턴스",
        building=building,
        origin=ConceptOrigin.CONTENT,
    )
    general_concept = Concept.objects.create(
        slug="turing-machine",
        name="튜링 기계",
        summary="계산 가능성을 정의하는 추상 기계",
        building=None,
        origin=ConceptOrigin.COLLECTED,
    )

    assert lab_concept.natural_key() == ("process",)
    assert Concept.objects.get_by_natural_key(*lab_concept.natural_key()).pk == lab_concept.pk
    assert general_concept.building is None
    assert Concept.objects.get_by_natural_key("turing-machine").pk == general_concept.pk

    # Building uses PROTECT when referenced by Concept
    with pytest.raises(ProtectedError):
        building.delete()


@pytest.mark.django_db
def test_concept_prerequisite_natural_key_and_constraints() -> None:
    c1 = Concept.objects.create(slug="process", name="프로세스")
    c2 = Concept.objects.create(slug="context-switch", name="문맥 교환")

    edge = ConceptPrerequisite.objects.create(concept=c2, prerequisite=c1)
    assert edge.natural_key() == ("context-switch", "process")
    assert ConceptPrerequisite.objects.get_by_natural_key(*edge.natural_key()).pk == edge.pk

    # Duplicate edge violates UniqueConstraint
    with pytest.raises(IntegrityError), transaction.atomic():
        ConceptPrerequisite.objects.create(concept=c2, prerequisite=c1)

    # Self-prerequisite violates CheckConstraint
    with pytest.raises(IntegrityError), transaction.atomic():
        ConceptPrerequisite.objects.create(concept=c1, prerequisite=c1)


@pytest.mark.django_db
def test_concept_source_natural_key_and_unique_constraint() -> None:
    concept = Concept.objects.create(slug="deadlock", name="교착 상태", origin="collected")
    fetched_at = datetime(2026, 12, 18, 0, 0, 0, tzinfo=UTC)
    url = "https://ko.wikipedia.org/wiki/%EA%B5%90%EC%B0%A9_%EC%83%81%ED%83%9C"

    source = ConceptSource.objects.create(
        concept=concept,
        source_url=url,
        license="CC BY-SA 4.0",
        fetched_at=fetched_at,
    )
    assert source.language == SourceLanguage.KO
    assert source.natural_key() == ("deadlock", url)
    assert ConceptSource.objects.get_by_natural_key(*source.natural_key()).pk == source.pk

    with pytest.raises(IntegrityError), transaction.atomic():
        ConceptSource.objects.create(
            concept=concept,
            source_url=url,
            license="CC BY-SA 4.0",
            language=SourceLanguage.EN,
            fetched_at=fetched_at,
        )


@pytest.mark.django_db
def test_video_natural_key_and_unique_constraint() -> None:
    concept = Concept.objects.create(slug="cpu-scheduling", name="CPU 스케줄링")
    fetched_at = datetime(2026, 12, 18, 0, 0, 0, tzinfo=UTC)
    published_at = datetime(2025, 1, 10, 9, 0, 0, tzinfo=UTC)

    video = Video.objects.create(
        concept=concept,
        youtube_id="dQw4w9WgXcQ",
        title="CPU 스케줄링 강의",
        channel="CS Lab",
        published_at=published_at,
        fetched_at=fetched_at,
    )
    assert video.natural_key() == ("cpu-scheduling", "dQw4w9WgXcQ")
    assert Video.objects.get_by_natural_key(*video.natural_key()).pk == video.pk

    with pytest.raises(IntegrityError), transaction.atomic():
        Video.objects.create(
            concept=concept,
            youtube_id="dQw4w9WgXcQ",
            title="중복 영상",
            channel="CS Lab",
            fetched_at=fetched_at,
        )


@pytest.mark.django_db
def test_natural_key_serialization_roundtrip() -> None:
    building = _create_building("os")
    c1 = Concept.objects.create(
        slug="process",
        name="프로세스",
        summary="실행 중인 프로그램",
        building=building,
        origin=ConceptOrigin.COLLECTED,
    )
    c2 = Concept.objects.create(
        slug="thread",
        name="스레드",
        summary="프로세스 내 실행 단위",
        building=building,
        origin=ConceptOrigin.COLLECTED,
    )
    fetched_at = datetime(2026, 12, 18, 0, 0, 0, tzinfo=UTC)
    edge = ConceptPrerequisite.objects.create(concept=c2, prerequisite=c1)
    src = ConceptSource.objects.create(
        concept=c1,
        source_url="https://ko.wikipedia.org/wiki/Process",
        license="CC BY-SA 4.0",
        language=SourceLanguage.KO,
        fetched_at=fetched_at,
    )
    vid = Video.objects.create(
        concept=c1,
        youtube_id="abc12345678",
        title="프로세스 강의",
        channel="OS Channel",
        published_at=None,
        fetched_at=fetched_at,
    )

    payload = serializers.serialize(
        "json",
        [building, c1, c2, edge, src, vid],
        use_natural_foreign_keys=True,
        use_natural_primary_keys=True,
    )

    # Clear and reload purely via natural keys
    Video.objects.all().delete()
    ConceptSource.objects.all().delete()
    ConceptPrerequisite.objects.all().delete()
    Concept.objects.all().delete()
    Building.objects.all().delete()

    for obj in serializers.deserialize("json", payload):
        obj.save()

    assert Building.objects.get_by_natural_key("os").name == "운영체제 연구동"
    assert Concept.objects.get_by_natural_key("thread").building.slug == "os"
    assert ConceptPrerequisite.objects.get_by_natural_key("thread", "process") is not None
    assert (
        ConceptSource.objects.get_by_natural_key("process", "https://ko.wikipedia.org/wiki/Process")
        is not None
    )
    assert Video.objects.get_by_natural_key("process", "abc12345678").channel == "OS Channel"
