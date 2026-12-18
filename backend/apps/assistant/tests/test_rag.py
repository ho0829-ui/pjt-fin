from __future__ import annotations

import json
from pathlib import Path

import httpx
import pytest
from django.test import override_settings

from apps.assistant import rag
from apps.assistant.content_sync import sync_content
from apps.assistant.models import RagChunk
from apps.assistant.tests.test_content_sync import _build_temp_content
from apps.campus.models import Building
from apps.labs.models import (
    Concept,
    ConceptOrigin,
    Experiment,
    ExperimentStatus,
    ExperimentType,
)


def _basis_vector(axis: int, dim: int = 1536) -> list[float]:
    vec = [0.0] * dim
    vec[axis] = 1.0
    return vec


def _seed_chunks(tmp_path: Path) -> tuple[Experiment, Experiment, Concept]:
    content_dir, schemas_dir = _build_temp_content(tmp_path)
    assert sync_content(content_dir=content_dir, schemas_dir=schemas_dir).status == "ok"

    os_exp = Experiment.objects.get(slug="cpu-scheduling")
    net_bldg = Building.objects.get(slug="network")
    panel_type = ExperimentType.objects.get(key="panel")

    net_exp = Experiment.objects.create(
        slug="tcp-handshake",
        building=net_bldg,
        type=panel_type,
        title="TCP 3-Way Handshake",
        config={"steps": [{"title": "SYN", "body": "SYN 전송"}]},
        status=ExperimentStatus.PUBLISHED,
        content="## TCP 연결\nSYN과 ACK 패킷을 주고받아 연결을 수립합니다.",
    )
    draft_exp = Experiment.objects.create(
        slug="os-draft-exp",
        building=os_exp.building,
        type=panel_type,
        title="비공개 실험",
        config={"steps": [{"title": "1", "body": "draft"}]},
        status=ExperimentStatus.DRAFT,
        content="## 초안\n라운드 로빈 문맥 교환 초안 내용",
    )
    collected_concept = Concept.objects.create(
        slug="virtual-memory",
        name="가상 메모리",
        summary="가상 메모리는 페이징과 라운드 로빈 스케줄링과 함께 운영체제의 핵심 기법입니다.",
        building=os_exp.building,
        origin=ConceptOrigin.COLLECTED,
    )

    RagChunk.objects.create(
        experiment=os_exp,
        heading="RR과 문맥 교환",
        content=(
            "CPU 스케줄링 실험실 — RR과 문맥 교환\n\n"
            "라운드 로빈은 타임 퀀텀마다 문맥 교환을 수행합니다."
        ),
        embedding=_basis_vector(0),
        embed_model="text-embedding-3-large",
        content_hash="h1",
    )
    RagChunk.objects.create(
        experiment=os_exp,
        heading="호위 효과",
        content=(
            "CPU 스케줄링 실험실 — 호위 효과\n\n"
            "비선점 FCFS에서는 긴 작업 뒤에 짧은 작업이 대기합니다."
        ),
        embedding=_basis_vector(1),
        embed_model="text-embedding-3-large",
        content_hash="h2",
    )
    RagChunk.objects.create(
        experiment=net_exp,
        heading="TCP 연결",
        content="TCP 3-Way Handshake — TCP 연결\n\nSYN과 ACK 패킷을 주고받아 연결을 수립합니다.",
        embedding=_basis_vector(2),
        embed_model="text-embedding-3-large",
        content_hash="h3",
    )
    RagChunk.objects.create(
        experiment=draft_exp,
        heading="초안",
        content="비공개 실험 — 초안\n\n라운드 로빈 문맥 교환 초안 내용",
        embedding=_basis_vector(0),
        embed_model="text-embedding-3-large",
        content_hash="h4",
    )
    RagChunk.objects.create(
        experiment=None,
        concept=collected_concept,
        heading="가상 메모리",
        content=(
            "가상 메모리\n\n"
            "가상 메모리는 페이징과 라운드 로빈 스케줄링과 함께 운영체제의 핵심 기법입니다."
        ),
        embedding=_basis_vector(0),
        embed_model="text-embedding-3-large",
        source_url="https://en.wikipedia.org/wiki/Virtual_memory",
        license="CC BY-SA 4.0",
        content_hash="h5",
    )
    return os_exp, net_exp, collected_concept


@pytest.mark.django_db
def test_rag_search_keyword_mode_in_mock_and_scope_filtering(tmp_path: Path) -> None:
    os_exp, _net_exp, collected_concept = _seed_chunks(tmp_path)

    # Mock mode -> keyword only; TA scope excludes draft experiments AND collected concept chunks
    with override_settings(LLM_MODE="mock"):
        ta_res = rag.search("라운드 로빈", experiment_slug=os_exp.slug, include_concepts=False)
    assert ta_res.mode == "keyword"
    assert len(ta_res.hits) == 1
    assert ta_res.hits[0].experiment_slug == "cpu-scheduling"
    assert ta_res.hits[0].heading == "RR과 문맥 교환"
    assert all(hit.experiment_id is not None for hit in ta_res.hits)
    assert all(hit.experiment_slug != "os-draft-exp" for hit in ta_res.hits)

    # Library scope (include_concepts=True) includes BOTH published experiment AND collected concept
    with override_settings(LLM_MODE="mock"):
        lib_res = rag.search("라운드 로빈", building_slug="os", include_concepts=True)
    assert lib_res.mode == "keyword"
    exp_slugs = {h.experiment_slug for h in lib_res.hits if h.experiment_slug}
    concept_slugs = {h.concept_slug for h in lib_res.hits if h.concept_slug}
    assert exp_slugs == {"cpu-scheduling"}
    assert concept_slugs == {collected_concept.slug}

    # Building scope filter isolates network building from os building
    with override_settings(LLM_MODE="mock"):
        net_res = rag.search("SYN ACK", building_slug="network", include_concepts=True)
    assert [h.experiment_slug for h in net_res.hits] == ["tcp-handshake"]


@pytest.mark.django_db
def test_rag_search_hybrid_mode_and_fallback_on_error_or_budget(tmp_path: Path) -> None:
    os_exp, _net_exp, _concept = _seed_chunks(tmp_path)

    # Live mode hybrid search: query text matches nothing by trigram ("quantum overhead"),
    # but vector axis=1 points directly to "호위 효과" -> vector branch finds it via RRF!
    def embed_ok(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content.decode("utf-8"))
        assert body["purpose"] == "query"
        return httpx.Response(
            200,
            json={
                "vectors": [_basis_vector(1)],
                "model": "text-embedding-3-large",
                "dim": 1536,
                "tokens": 4,
            },
        )

    with override_settings(LLM_MODE="live"):
        hybrid_res = rag.search(
            "unrelated english query",
            experiment_slug=os_exp.slug,
            include_concepts=False,
            transport=httpx.MockTransport(embed_ok),
        )
    assert hybrid_res.mode == "hybrid"
    assert hybrid_res.embed_model == "text-embedding-3-large"
    assert hybrid_res.query_embed_tokens == 4
    assert hybrid_res.hits[0].heading == "호위 효과"
    assert hybrid_res.budget_exceeded is False

    # Embedding 503 failure -> falls back cleanly to keyword mode
    def embed_fail(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            503,
            json={
                "error": {
                    "code": "AI_UNAVAILABLE",
                    "message": "upstream down",
                    "details": {"reason": "upstream_error"},
                    "trace_id": "tr_1",
                }
            },
        )

    with override_settings(LLM_MODE="live"):
        fallback_err = rag.search(
            "라운드 로빈",
            experiment_slug=os_exp.slug,
            transport=httpx.MockTransport(embed_fail),
        )
    assert fallback_err.mode == "keyword"
    assert fallback_err.hits[0].heading == "RR과 문맥 교환"

    # Budget exceeded (429) -> falls back to keyword mode with budget_exceeded=True
    def embed_budget(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            429,
            json={
                "error": {
                    "code": "AI_BUDGET_EXCEEDED",
                    "message": "예산 초과",
                    "details": {},
                    "trace_id": "tr_2",
                }
            },
        )

    with override_settings(LLM_MODE="live"):
        fallback_budget = rag.search(
            "라운드 로빈",
            experiment_slug=os_exp.slug,
            transport=httpx.MockTransport(embed_budget),
        )
    assert fallback_budget.mode == "keyword"
    assert fallback_budget.budget_exceeded is True
    assert fallback_budget.hits[0].heading == "RR과 문맥 교환"
