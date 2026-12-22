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


def _seed_focus_fixture(tmp_path: Path) -> tuple[Experiment, Experiment]:
    """Same building: a focus experiment with 1 weaker chunk, another with 6 strong chunks."""
    os_exp, _net_exp, _concept = _seed_chunks(tmp_path)
    panel_type = ExperimentType.objects.get(key="panel")
    focus_exp = Experiment.objects.create(
        slug="sync-focus",
        building=os_exp.building,
        type=panel_type,
        title="동기화 실험",
        config={"steps": [{"title": "1", "body": "x"}]},
        status=ExperimentStatus.PUBLISHED,
        content="## 소유권\n세마포어 소유권",
    )
    other_exp = Experiment.objects.create(
        slug="sync-other",
        building=os_exp.building,
        type=panel_type,
        title="다른 동기화 실험",
        config={"steps": [{"title": "1", "body": "x"}]},
        status=ExperimentStatus.PUBLISHED,
        content="## 뮤텍스\n세마포어 뮤텍스 소유권",
    )
    # Focus chunk first (lowest id) so id tie-breaks can never favour it.
    RagChunk.objects.create(
        experiment=focus_exp,
        heading="세마포어와 소유권",
        content="동기화 실험 — 세마포어와 소유권\n\n이진 세마포어에는 소유권 개념이 없습니다.",
        embedding=_basis_vector(5),
        embed_model="text-embedding-3-large",
        content_hash="f1",
    )
    for i in range(6):
        RagChunk.objects.create(
            experiment=other_exp,
            heading=f"뮤텍스 {i}",
            content=f"다른 동기화 실험 — 뮤텍스 {i}\n\n세마포어 뮤텍스 소유권 비교 {i}",
            embedding=_basis_vector(10 + i),
            embed_model="text-embedding-3-large",
            content_hash=f"o{i}",
        )
    return focus_exp, other_exp


@pytest.mark.django_db
def test_rag_current_experiment_chunks_get_extra_rrf_list(tmp_path: Path) -> None:
    focus_exp, other_exp = _seed_focus_fixture(tmp_path)
    query = "세마포어 뮤텍스 소유권"

    # No experiment context: plain two-list RRF over the building; the weaker focus chunk
    # ranks 7th by trigram and stays outside the top 5.
    with override_settings(LLM_MODE="mock"):
        plain = rag.search(query, building_slug="os", include_concepts=False, limit=5)
    assert plain.mode == "keyword"
    assert [h.experiment_slug for h in plain.hits] == [other_exp.slug] * 5
    # Keyword mode without context = trigram list only: 1/(k+rank) per hit, unchanged.
    assert [h.score for h in plain.hits] == pytest.approx(
        [1.0 / (rag.RRF_K + r) for r in range(1, 6)]
    )

    # With the current experiment: its chunk gets a third list (rank 1 there) and enters the top 5.
    with override_settings(LLM_MODE="mock"):
        focused = rag.search(query, experiment_slug=focus_exp.slug, include_concepts=False)
    assert focused.mode == "keyword"
    assert len(focused.hits) == 5
    assert focused.hits[0].experiment_slug == focus_exp.slug
    assert focused.hits[0].heading == "세마포어와 소유권"
    assert focused.hits[0].score == pytest.approx(1.0 / (rag.RRF_K + 7) + 1.0 / (rag.RRF_K + 1))
    # Other experiments' chunks keep their plain scores.
    assert [h.score for h in focused.hits[1:]] == pytest.approx(
        [1.0 / (rag.RRF_K + r) for r in range(1, 5)]
    )


@pytest.mark.django_db
def test_rag_focus_list_needs_a_match_and_published_experiment(tmp_path: Path) -> None:
    focus_exp, other_exp = _seed_focus_fixture(tmp_path)

    # Keyword mode: a focus chunk that does not match the query is not pulled in.
    with override_settings(LLM_MODE="mock"):
        res = rag.search("SYN ACK 패킷", experiment_slug=focus_exp.slug, include_concepts=False)
    assert all(h.experiment_slug != focus_exp.slug for h in res.hits)

    # Unknown / draft experiment slug: no focus list (same as no context within all buildings).
    focus_exp.status = ExperimentStatus.DRAFT
    focus_exp.save(update_fields=["status", "updated_at"])
    with override_settings(LLM_MODE="mock"):
        draft = rag.search("세마포어 뮤텍스 소유권", experiment_slug=focus_exp.slug)
        unscoped = rag.search("세마포어 뮤텍스 소유권")
    assert [h.chunk_id for h in draft.hits] == [h.chunk_id for h in unscoped.hits]
    assert {h.experiment_slug for h in draft.hits} == {other_exp.slug}


@pytest.mark.django_db
def test_rag_focus_list_uses_vector_ranking_in_hybrid_mode(tmp_path: Path) -> None:
    focus_exp, other_exp = _seed_focus_fixture(tmp_path)
    query_vec = _basis_vector(10)  # points at other_exp chunk 0

    with override_settings(LLM_MODE="live"):
        plain = rag.search(
            "unrelated english query",
            building_slug="os",
            query_embedding=query_vec,
            embed_model="text-embedding-3-large",
        )
        focused = rag.search(
            "unrelated english query",
            experiment_slug=focus_exp.slug,
            query_embedding=query_vec,
            embed_model="text-embedding-3-large",
        )
    assert plain.mode == focused.mode == "hybrid"
    assert plain.hits[0].heading == "뮤텍스 0"
    plain_focus = [h for h in plain.hits if h.experiment_slug == focus_exp.slug]
    assert len(plain_focus) == 1 and plain.hits[0].experiment_slug != focus_exp.slug
    # The focus chunk is 1st in the focus list (ranked by vector distance within the
    # experiment) on top of its building-wide vector rank, so it leads; the best vector match
    # of another experiment stays in the top 5 right behind it.
    assert focused.hits[0].experiment_slug == focus_exp.slug
    assert focused.hits[0].score == pytest.approx(plain_focus[0].score + 1.0 / (rag.RRF_K + 1))
    assert focused.hits[1].heading == "뮤텍스 0"
    assert focused.hits[1].score == pytest.approx(plain.hits[0].score)
    assert other_exp.slug in {h.experiment_slug for h in focused.hits}


@pytest.mark.django_db
def test_rag_focus_list_does_not_push_out_other_experiment_match(tmp_path: Path) -> None:
    """A question about another experiment keeps its best chunk in the top 5 (focus list <= 3)."""
    focus_exp, other_exp = _seed_focus_fixture(tmp_path)
    # Four more focus chunks (five in total), all slightly similar to the query vector so that they
    # follow the best match in the building-wide vector list.
    for i in range(4):
        vec = _basis_vector(20 + i)
        vec[10] = 0.5 - i * 0.05
        RagChunk.objects.create(
            experiment=focus_exp,
            heading=f"현재 실험 {i}",
            content=f"동기화 실험 — 현재 실험 {i}\n\n다른 이야기 {i}",
            embedding=vec,
            embed_model="text-embedding-3-large",
            content_hash=f"fx{i}",
        )
    RagChunk.objects.filter(heading="세마포어와 소유권").update(
        embedding=[0.2 if axis == 10 else v for axis, v in enumerate(_basis_vector(5))]
    )

    with override_settings(LLM_MODE="live"):
        res = rag.search(
            "unrelated english query",
            experiment_slug=focus_exp.slug,
            query_embedding=_basis_vector(10),  # exactly other_exp chunk 0
            embed_model="text-embedding-3-large",
        )
    assert res.mode == "hybrid"
    assert len(res.hits) == 5
    assert "뮤텍스 0" in [h.heading for h in res.hits if h.experiment_slug == other_exp.slug]
    # The current experiment is still preferred: its three best chunks lead.
    assert [h.heading for h in res.hits[:3]] == ["현재 실험 0", "현재 실험 1", "현재 실험 2"]


@pytest.mark.django_db
def test_semantic_cache_is_keyed_by_experiment(tmp_path: Path) -> None:
    """A cached answer for one experiment is never served for another (same question vector)."""
    from datetime import timedelta

    from apps.assistant.chat import lookup_semantic_cache
    from apps.assistant.models import SemanticCache
    from apps.common.time import utc_now

    focus_exp, other_exp = _seed_focus_fixture(tmp_path)
    vec = _basis_vector(42)
    SemanticCache.objects.create(
        experiment=other_exp,
        hint_level=1,
        question="세마포어 뮤텍스 소유권",
        question_embedding=vec,
        answer="다른 실험 답",
        sources=[{"experiment_slug": other_exp.slug, "heading": "뮤텍스 0"}],
        embed_model="text-embedding-3-large",
        hit_count=0,
        expires_at=utc_now() + timedelta(days=1),
    )
    other_exp.refresh_from_db()
    focus_exp.refresh_from_db()

    hit = lookup_semantic_cache(
        experiment=other_exp,
        hint_level=1,
        embed_model="text-embedding-3-large",
        question="세마포어 뮤텍스 소유권",
        query_embedding=vec,
    )
    assert hit is not None and hit.answer == "다른 실험 답"
    assert (
        lookup_semantic_cache(
            experiment=focus_exp,
            hint_level=1,
            embed_model="text-embedding-3-large",
            question="세마포어 뮤텍스 소유권",
            query_embedding=vec,
        )
        is None
    )
