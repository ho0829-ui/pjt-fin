from __future__ import annotations

import logging
from typing import Any
from unittest.mock import Mock

import pytest
from rest_framework.test import APIClient

from apps.assistant import guards, rag
from apps.assistant.models import RagChunk
from apps.common.exceptions import ApiError, ErrorCode, ServiceUnavailable
from apps.common.redis import get_redis
from apps.labs.models import Experiment, ExperimentStatus
from apps.library.tests.factories import (
    LIVE_MODEL,
    make_building,
    make_concept,
    make_concept_chunk,
    make_doc_chunk,
    make_experiment,
    unit_vector,
)

URL = "/api/v1/library/search"
pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def _mock_mode(settings: Any) -> None:
    settings.LLM_MODE = "mock"


@pytest.fixture
def seeded() -> Experiment:
    os_lab = make_building("os", 1)
    network = make_building("network", 2)
    cpu = make_experiment(os_lab, "cpu-scheduling", title="CPU 스케줄링")
    make_doc_chunk(cpu, "실험 방법", "- **라운드 로빈**은 `quantum`마다\n  문맥을 바꾼다.")
    draft = make_experiment(os_lab, "secret-draft", status=ExperimentStatus.DRAFT)
    make_doc_chunk(draft, "초안", "라운드 로빈 초안")
    tcp = make_experiment(network, "tcp", title="TCP 연결")
    make_doc_chunk(tcp, "비교", "라운드 로빈 방식의 부하 분산", axis=1)
    concept = make_concept(
        "round-robin",
        os_lab,
        name="라운드 로빈 스케줄링",
        summary="라운드 로빈은 *.sys 파일처럼\n차례로 처리한다.",
    )
    make_concept_chunk(concept, axis=2)
    return cpu


@pytest.fixture
def live_embed(settings: Any, monkeypatch: pytest.MonkeyPatch) -> Mock:
    settings.LLM_MODE = "live"
    embed = Mock(return_value={"vectors": [unit_vector()], "model": LIVE_MODEL, "tokens": 4})
    monkeypatch.setattr(rag.proxy, "embed", embed)
    return embed


def _search(client: APIClient, **params: Any) -> dict[str, Any]:
    response = client.get(URL, params)
    assert response.status_code == 200, response.content
    return response.json()["data"]


def test_returns_docs_and_attributed_concepts(api_client: APIClient, seeded: Experiment) -> None:
    data = _search(api_client, q="  라운드 \n 로빈 ", building_slug="os")

    assert data["query"] == "라운드 로빈"
    assert data["mode"] == "keyword"
    by_kind = {item.pop("kind"): item for item in data["results"]}
    assert len(data["results"]) == 2
    assert by_kind["doc"].pop("score") > 0
    assert by_kind["doc"] == {
        "title": "CPU 스케줄링",
        "building_slug": "os",
        "heading": "실험 방법",
        "snippet": "라운드 로빈은 quantum마다 문맥을 바꾼다.",
        "doc_slug": "cpu-scheduling",
        "concept_slug": None,
        "source_url": None,
        "license": None,
    }
    assert by_kind["concept"].pop("score") > 0
    assert by_kind["concept"] == {
        "title": "라운드 로빈 스케줄링",
        "building_slug": "os",
        "heading": None,
        "snippet": "라운드 로빈은 *.sys 파일처럼 차례로 처리한다.",
        "doc_slug": None,
        "concept_slug": "round-robin",
        "source_url": "https://ko.wikipedia.org/wiki/round-robin",
        "license": "CC BY-SA 4.0",
    }


@pytest.mark.parametrize("missing", ["source_url", "license"])
def test_concept_without_attribution_is_left_out(
    api_client: APIClient, seeded: Experiment, missing: str
) -> None:
    RagChunk.objects.filter(concept__isnull=False).update(**{missing: None})
    results = _search(api_client, q="라운드 로빈")["results"]
    assert {item["kind"] for item in results} == {"doc"}


@pytest.mark.parametrize("mode", ["mock", "live"])
def test_draft_never_appears(
    api_client: APIClient, seeded: Experiment, live_embed: Mock, settings: Any, mode: str
) -> None:
    settings.LLM_MODE = mode
    data = _search(api_client, q="라운드 로빈")
    assert {item["doc_slug"] for item in data["results"]} == {"cpu-scheduling", "tcp", None}

    seeded.status = ExperimentStatus.DRAFT
    seeded.save()
    data = _search(api_client, q="라운드 로빈")
    assert {item["doc_slug"] for item in data["results"]} == {"tcp", None}


def test_unknown_building_is_empty_not_an_error(api_client: APIClient, seeded: Experiment) -> None:
    assert _search(api_client, q="라운드 로빈", building_slug="nowhere")["results"] == []


def test_limit_default_and_bounds(api_client: APIClient) -> None:
    building = make_building("os")
    for i in range(20):
        make_doc_chunk(make_experiment(building, f"exp-{i}"), "절", "페이지 교체 알고리즘")

    assert len(_search(api_client, q="페이지")["results"]) == 10
    assert len(_search(api_client, q="페이지", limit=1)["results"]) == 1
    assert len(_search(api_client, q="페이지", limit=20)["results"]) == 20


def test_one_document_shows_at_most_two_sections(api_client: APIClient) -> None:
    building = make_building("os")
    long_doc = make_experiment(building, "long")
    for i in range(5):
        make_doc_chunk(long_doc, f"절 {i}", "페이지 교체 페이지 교체")
    make_doc_chunk(make_experiment(building, "other"), "절", "페이지 교체")
    for i in range(3):
        make_concept_chunk(make_concept(f"concept-{i}", building, summary="페이지 교체"))

    # 걸러 낸 자리는 다음 순위의 다른 글이 채운다
    results = _search(api_client, q="페이지 교체", limit=5)["results"]
    assert [item["doc_slug"] for item in results].count("long") == 2
    assert len(results) == 5
    scores = [item["score"] for item in results]
    assert scores == sorted(scores, reverse=True)


def test_query_length_is_checked_after_cleaning_spaces(api_client: APIClient) -> None:
    assert _search(api_client, q="가")["query"] == "가"
    assert _search(api_client, q="가" * 100)["query"] == "가" * 100
    padded = "가" * 50 + " " * 80 + "나" * 49
    assert len(_search(api_client, q=padded)["query"]) == 100


@pytest.mark.parametrize(
    ("params", "field"),
    [
        ({}, "q"),
        ({"q": ""}, "q"),
        ({"q": " \t\n "}, "q"),
        ({"q": "가" * 101}, "q"),
        ({"q": "a\x00b"}, "q"),
        ({"q": "큐", "limit": 0}, "limit"),
        ({"q": "큐", "limit": 21}, "limit"),
        ({"q": "큐", "limit": "many"}, "limit"),
        ({"q": "큐", "building_slug": ""}, "building_slug"),
        ({"q": "큐", "building_slug": "o s"}, "building_slug"),
    ],
)
def test_invalid_parameters(
    api_client: APIClient, live_embed: Mock, params: dict[str, Any], field: str
) -> None:
    response = api_client.get(URL, params)
    assert response.status_code == 400
    error = response.json()["error"]
    assert error["code"] == "VALIDATION_FAILED"
    assert list(error["details"]) == [field]
    live_embed.assert_not_called()


def test_live_mode_embeds_the_question_on_the_shared_budget(
    api_client: APIClient, seeded: Experiment, live_embed: Mock
) -> None:
    assert _search(api_client, q=" 라운드  로빈 ")["mode"] == "hybrid"
    live_embed.assert_called_once()
    assert live_embed.call_args.args == (["라운드 로빈"],)
    # ai-proxy는 purpose=query인 임베딩만 `ai:budget`에 더한다
    assert live_embed.call_args.kwargs["purpose"] == "query"


@pytest.mark.parametrize(
    "error",
    [
        ServiceUnavailable(code=ErrorCode.AI_UNAVAILABLE),
        ApiError(status_code=429, code=ErrorCode.AI_BUDGET_EXCEEDED, message="예산 초과"),
    ],
)
def test_embedding_failure_falls_back_to_keyword(
    api_client: APIClient, seeded: Experiment, live_embed: Mock, error: ApiError
) -> None:
    live_embed.side_effect = error
    data = _search(api_client, q="라운드 로빈")
    assert data["mode"] == "keyword"
    assert len(data["results"]) == 3


def test_spent_budget_skips_the_embedding_call(
    api_client: APIClient, seeded: Experiment, live_embed: Mock, settings: Any
) -> None:
    settings.AI_DAILY_BUDGET_TOKENS = 1000
    get_redis().set(guards.ai_budget_key(), 1000, ex=60)
    data = _search(api_client, q="라운드 로빈")
    assert data["mode"] == "keyword"
    assert len(data["results"]) == 3
    live_embed.assert_not_called()


def test_rate_limit_per_ip_blocks_before_embedding(
    api_client: APIClient, seeded: Experiment, live_embed: Mock, settings: Any
) -> None:
    settings.LIBRARY_SEARCH_RATE_LIMIT_PER_MIN = 2
    remaining = []
    for _ in range(2):
        response = api_client.get(URL, {"q": "큐"})
        assert response.status_code == 200
        assert response["Cache-Control"] == "no-store"
        remaining.append(response["X-RateLimit-Remaining"])
    assert remaining == ["1", "0"]

    blocked = api_client.get(URL, {"q": "큐"})
    assert blocked.status_code == 429
    assert blocked.json()["error"]["code"] == "RATE_LIMITED"
    assert 1 <= int(blocked["Retry-After"]) <= 60
    assert live_embed.call_count == 2

    assert api_client.get(URL, {"q": "큐"}, REMOTE_ADDR="203.0.113.9").status_code == 200


def test_broken_token_does_not_block_public_search(api_client: APIClient) -> None:
    assert api_client.get(URL, {"q": "큐"}, HTTP_AUTHORIZATION="Bearer x.y.z").status_code == 200


def test_query_text_is_not_logged(
    api_client: APIClient,
    live_embed: Mock,
    caplog: pytest.LogCaptureFixture,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    for name in ("apps", "django"):
        monkeypatch.setattr(logging.getLogger(name), "propagate", True)
    caplog.set_level(logging.DEBUG)
    live_embed.side_effect = ServiceUnavailable(code=ErrorCode.AI_UNAVAILABLE)
    api_client.get(URL, {"q": "privateword"})
    api_client.get(URL, {"q": "privateword", "limit": 99})
    app_logs = [r for r in caplog.records if not r.name.startswith("django.db")]
    assert any("falling back" in r.getMessage() for r in app_logs)
    assert all("privateword" not in r.getMessage() for r in app_logs)


def test_query_count_does_not_grow_with_documents(
    api_client: APIClient, django_assert_num_queries: Any
) -> None:
    building = make_building("os")
    for i in range(3):
        make_doc_chunk(make_experiment(building, f"exp-{i}"), "절", "페이지 교체")
    with django_assert_num_queries(4) as first:
        assert len(_search(api_client, q="페이지", limit=20)["results"]) == 3
    for i in range(3, 12):
        make_doc_chunk(make_experiment(building, f"exp-{i}"), "절", "페이지 교체")
        concept = make_concept(f"concept-{i}", building, summary="페이지 교체")
        make_concept_chunk(concept)
    with django_assert_num_queries(len(first)):
        assert len(_search(api_client, q="페이지", limit=20)["results"]) > 3
