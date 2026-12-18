from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

import pytest
from django.db import transaction
from rest_framework.test import APIClient

from apps.campus.models import Building, BuildingKind, BuildingStatus
from apps.common.cache import cache_off_key, invalidate
from apps.common.redis import get_redis
from apps.labs.models import (
    Concept,
    ConceptOrigin,
    ConceptPrerequisite,
    ConceptSource,
    Experiment,
    ExperimentConcept,
    ExperimentStatus,
    ExperimentType,
    ExperimentTypeKey,
    SourceLanguage,
    Video,
)


def _seed_labs_fixture() -> dict[str, Any]:
    b_os = Building.objects.create(
        slug="os",
        kind=BuildingKind.LAB,
        name="운영체제 연구동",
        status=BuildingStatus.OPEN,
        map_slot="lab-1",
        theme="engine_room",
        color="#F28C38",
        sort_order=1,
    )
    b_net = Building.objects.create(
        slug="network",
        kind=BuildingKind.LAB,
        name="네트워크 연구동",
        status=BuildingStatus.OPEN,
        map_slot="lab-2",
        theme="harbor_post_office",
        color="#3B8BEB",
        sort_order=2,
    )
    cpu_type = ExperimentType.objects.create(
        key=ExperimentTypeKey.CPU_SCHEDULER,
        name="CPU 스케줄러",
        config_schema={"type": "object"},
        version=1,
    )
    c_proc = Concept.objects.create(
        slug="process",
        name="프로세스",
        summary="실행 중인 프로그램",
        building=b_os,
        origin=ConceptOrigin.CONTENT,
    )
    c_sched = Concept.objects.create(
        slug="cpu-scheduling",
        name="CPU 스케줄링",
        summary="CPU를 할당하는 정책",
        building=b_os,
        origin=ConceptOrigin.CONTENT,
    )
    c_rr = Concept.objects.create(
        slug="round-robin",
        name="라운드 로빈",
        summary="타임 퀀텀 기반 스케줄링",
        building=b_os,
        origin=ConceptOrigin.CONTENT,
    )
    c_tcp = Concept.objects.create(
        slug="tcp",
        name="TCP",
        summary="연결 지향 전송 프로토콜",
        building=b_net,
        origin=ConceptOrigin.COLLECTED,
    )
    c_general = Concept.objects.create(
        slug="turing-machine",
        name="튜링 기계",
        summary="일반 CS 개념",
        building=None,
        origin=ConceptOrigin.COLLECTED,
    )

    ConceptPrerequisite.objects.create(concept=c_sched, prerequisite=c_proc)
    ConceptPrerequisite.objects.create(concept=c_rr, prerequisite=c_sched)
    ConceptPrerequisite.objects.create(concept=c_rr, prerequisite=c_general)

    fetched_at = datetime(2026, 12, 18, 0, 0, 0, tzinfo=UTC)
    ConceptSource.objects.create(
        concept=c_sched,
        source_url="https://ko.wikipedia.org/wiki/CPU_scheduling",
        license="CC BY-SA 4.0",
        language=SourceLanguage.KO,
        fetched_at=fetched_at,
    )
    Video.objects.create(
        concept=c_sched,
        youtube_id="vid00000001",
        title="CPU 스케줄링 핵심 강의",
        channel="CS Campus",
        published_at=datetime(2025, 3, 1, 12, 0, 0, tzinfo=UTC),
        fetched_at=fetched_at,
    )

    exp_pub = Experiment.objects.create(
        slug="cpu-scheduling",
        building=b_os,
        type=cpu_type,
        title="CPU 스케줄링 실험실",
        config={"algorithm": "FCFS", "quantum": 2},
        misconceptions=[
            {
                "id": "m-sjf",
                "text": "SJF가 항상 평균 대기 시간이 최소다",
                "config": {"algorithm": "SJF", "processes": []},
            }
        ],
        is_flagship=True,
        difficulty=2,
        content="## 개념 소개\nCPU 스케줄링 본문",
        sources=[{"title": "OSTEP", "url": "https://example.com/ostep", "license": "Free"}],
        status=ExperimentStatus.PUBLISHED,
        sort_order=1,
    )
    exp_draft = Experiment.objects.create(
        slug="draft-exp",
        building=b_os,
        type=cpu_type,
        title="초안 실험",
        difficulty=1,
        status=ExperimentStatus.DRAFT,
        sort_order=2,
    )
    ExperimentConcept.objects.create(experiment=exp_pub, concept=c_proc)
    ExperimentConcept.objects.create(experiment=exp_pub, concept=c_sched)
    ExperimentConcept.objects.create(experiment=exp_draft, concept=c_sched)

    return {
        "b_os": b_os,
        "b_net": b_net,
        "c_proc": c_proc,
        "c_sched": c_sched,
        "c_rr": c_rr,
        "c_tcp": c_tcp,
        "c_general": c_general,
        "exp_pub": exp_pub,
        "exp_draft": exp_draft,
    }


@pytest.mark.django_db
def test_experiment_detail_published_strips_misconception_config_and_hides_draft() -> None:
    _seed_labs_fixture()
    client = APIClient()

    res = client.get("/api/v1/experiments/cpu-scheduling")
    assert res.status_code == 200
    body = res.json()
    assert body["meta"] == {}
    data = body["data"]
    assert data["slug"] == "cpu-scheduling"
    assert data["building_slug"] == "os"
    assert data["type_key"] == "cpu_scheduler"
    assert data["config"] == {"algorithm": "FCFS", "quantum": 2}
    assert data["content"] == "## 개념 소개\nCPU 스케줄링 본문"
    assert data["sources"] == [
        {"title": "OSTEP", "url": "https://example.com/ostep", "license": "Free"}
    ]
    # Advisor simulator config must NOT leak into public misconceptions
    assert data["misconceptions"] == [{"id": "m-sjf", "text": "SJF가 항상 평균 대기 시간이 최소다"}]
    assert [c["slug"] for c in data["concepts"]] == ["cpu-scheduling", "process"]

    # Draft and missing experiments -> 404 (D38)
    res_draft = client.get("/api/v1/experiments/draft-exp")
    assert res_draft.status_code == 404
    assert res_draft.json()["error"]["code"] == "NOT_FOUND"

    res_missing = client.get("/api/v1/experiments/unknown-exp")
    assert res_missing.status_code == 404
    assert res_missing.json()["error"]["code"] == "NOT_FOUND"

    # Method restriction
    res_405 = client.post("/api/v1/experiments/cpu-scheduling", {}, format="json")
    assert res_405.status_code == 405
    assert res_405.json()["error"]["code"] == "VALIDATION_FAILED"


@pytest.mark.django_db
def test_concepts_list_graph_building_filter_and_validation() -> None:
    _seed_labs_fixture()
    client = APIClient()

    res_all = client.get("/api/v1/concepts")
    assert res_all.status_code == 200
    assert res_all.json()["meta"] == {}
    concepts = res_all.json()["data"]["concepts"]
    by_slug = {c["slug"]: c for c in concepts}
    assert set(by_slug.keys()) == {
        "cpu-scheduling",
        "process",
        "round-robin",
        "tcp",
        "turing-machine",
    }
    assert by_slug["turing-machine"]["building_slug"] is None
    assert by_slug["turing-machine"]["origin"] == "collected"
    assert by_slug["round-robin"]["prerequisite_slugs"] == ["cpu-scheduling", "turing-machine"]

    # Valid building_slug filter
    res_os = client.get("/api/v1/concepts?building_slug=os")
    assert res_os.status_code == 200
    assert [c["slug"] for c in res_os.json()["data"]["concepts"]] == [
        "cpu-scheduling",
        "process",
        "round-robin",
    ]

    # Invalid / empty / repeated building_slug -> 400 VALIDATION_FAILED (§6 cache bloat guard)
    for bad_query in (
        "?building_slug=nonexistent",
        "?building_slug=",
        "?building_slug=os&building_slug=os",
    ):
        res_bad = client.get(f"/api/v1/concepts{bad_query}")
        assert res_bad.status_code == 400
        assert res_bad.json()["error"]["code"] == "VALIDATION_FAILED"
        assert "building_slug" in res_bad.json()["error"]["details"]

    res_405 = client.post("/api/v1/concepts", {}, format="json")
    assert res_405.status_code == 405


@pytest.mark.django_db
def test_concept_detail_and_videos_endpoints() -> None:
    _seed_labs_fixture()
    client = APIClient()

    res = client.get("/api/v1/concepts/cpu-scheduling")
    assert res.status_code == 200
    data = res.json()["data"]
    assert data["slug"] == "cpu-scheduling"
    assert data["summary"] == "CPU를 할당하는 정책"
    assert data["building_slug"] == "os"
    assert len(data["sources"]) == 1
    assert data["sources"][0]["license"] == "CC BY-SA 4.0"
    assert [p["slug"] for p in data["prerequisites"]] == ["process"]
    assert [n["slug"] for n in data["next_concepts"]] == ["round-robin"]
    # Only published experiments appear (draft-exp excluded)
    assert [e["slug"] for e in data["experiments"]] == ["cpu-scheduling"]

    res_404 = client.get("/api/v1/concepts/no-such-concept")
    assert res_404.status_code == 404
    assert res_404.json()["error"]["code"] == "NOT_FOUND"

    res_vid = client.get("/api/v1/concepts/cpu-scheduling/videos")
    assert res_vid.status_code == 200
    videos = res_vid.json()["data"]["videos"]
    assert len(videos) == 1
    assert videos[0]["youtube_id"] == "vid00000001"
    assert videos[0]["title"] == "CPU 스케줄링 핵심 강의"
    assert videos[0]["channel"] == "CS Campus"
    assert videos[0]["published_at"] is not None

    res_vid_404 = client.get("/api/v1/concepts/no-such-concept/videos")
    assert res_vid_404.status_code == 404
    assert res_vid_404.json()["error"]["code"] == "NOT_FOUND"

    assert client.post("/api/v1/concepts/cpu-scheduling", {}, format="json").status_code == 405
    assert (
        client.post("/api/v1/concepts/cpu-scheduling/videos", {}, format="json").status_code == 405
    )


@pytest.mark.django_db
def test_labs_public_endpoints_cache_hit_cache_off_and_invalidation(
    django_assert_num_queries: Any,
    django_capture_on_commit_callbacks: Any,
) -> None:
    seeded = _seed_labs_fixture()
    client = APIClient()

    endpoints = [
        "/api/v1/experiments/cpu-scheduling",
        "/api/v1/concepts",
        "/api/v1/concepts?building_slug=os",
        "/api/v1/concepts/cpu-scheduling",
        "/api/v1/concepts/cpu-scheduling/videos",
    ]
    for url in endpoints:
        first = client.get(url)
        assert first.status_code == 200
        with django_assert_num_queries(0):
            second = client.get(url)
        assert second.status_code == 200
        assert second.json() == first.json()

    # Mutate experiment title in DB; cache serves old title until cache_off or invalidate
    Experiment.objects.filter(pk=seeded["exp_pub"].pk).update(title="새 제목 v2")
    with django_assert_num_queries(0):
        stale = client.get("/api/v1/experiments/cpu-scheduling")
    assert stale.json()["data"]["title"] == "CPU 스케줄링 실험실"

    # cache_off bypasses cache
    get_redis().set(cache_off_key(), "1", ex=30)
    live = client.get("/api/v1/experiments/cpu-scheduling")
    assert live.json()["data"]["title"] == "새 제목 v2"
    get_redis().delete(cache_off_key())

    # transaction.on_commit(invalidate) clears cache so subsequent GET returns new value
    with django_capture_on_commit_callbacks(execute=True):
        with transaction.atomic():
            Experiment.objects.filter(pk=seeded["exp_pub"].pk).update(title="새 제목 v3")
            transaction.on_commit(invalidate)

    fresh = client.get("/api/v1/experiments/cpu-scheduling")
    assert fresh.status_code == 200
    assert fresh.json()["data"]["title"] == "새 제목 v3"
