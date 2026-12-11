"""F-LIB 도서관 (S21): GET /library/search (Core → AI), /library/docs, /library/docs/{slug}."""

from __future__ import annotations

import json
import socket
from collections.abc import AsyncIterator, Callable
from typing import Any

import httpx2
import pytest
from tests._fixtures import DbClient
from tests.test_control_room_support import (
    API,
    CtrlEnv,
    assert_matches_openapi,
    ctrl_env,
)

from app.ai_client import AiClient, get_ai_client
from app.main import app
from app.services.library import make_snippet
from campus_common import get_settings
from campus_common.models import Building, Concept, Experiment, ExperimentConcept, ExperimentType

SEARCH = f"{API}/library/search"
DOCS = f"{API}/library/docs"


@pytest.fixture
async def env(db_client: DbClient, monkeypatch: pytest.MonkeyPatch) -> AsyncIterator[CtrlEnv]:
    async with ctrl_env(db_client, monkeypatch) as value:
        yield value
    app.dependency_overrides.pop(get_ai_client, None)


async def _seed(env: CtrlEnv) -> None:
    s = env.session
    os_lab = Building(
        slug="os",
        kind="lab",
        name="운영체제 연구동",
        status="open",
        map_slot="lab-1",
        color="#F28C38",
        sort_order=2,
    )
    net = Building(
        slug="network",
        kind="lab",
        name="네트워크 연구동",
        status="open",
        map_slot="lab-2",
        color="#3388CC",
        sort_order=1,
    )
    empty = Building(
        slug="db",
        kind="lab",
        name="DB 연구동",
        status="construction",
        map_slot="lab-3",
        color="#22AA66",
        sort_order=0,
    )
    s.add_all(
        [
            os_lab,
            net,
            empty,
            ExperimentType(key="cpu_scheduler", name="CPU", config_schema={}),
            ExperimentType(key="panel", name="패널", config_schema={}),
            ExperimentType(key="url_journey", name="URL", config_schema={}),
        ]
    )
    await s.flush()

    def exp(slug: str, building: Building, type_key: str, **kw: Any) -> Experiment:
        return Experiment(
            slug=slug,
            building_id=building.id,
            type_key=type_key,
            title=kw.pop("title", slug),
            config={},
            difficulty=kw.pop("difficulty", 1),
            content_path=f"content/{building.slug}/{slug}.md",
            content_hash=slug.ljust(64, "0")[:64],
            status=kw.pop("status", "published"),
            **kw,
        )

    cpu = exp(
        "cpu-scheduling",
        os_lab,
        "cpu_scheduler",
        title="CPU 스케줄링 실험실",
        difficulty=2,
        is_flagship=True,
        sort_order=1,
        content="## 개념 소개\nCPU 스케줄링은 …\n",
        sources=[
            {"title": "Scheduling", "url": "https://example.org/s", "license": "CC BY-SA 4.0"},
            {"title": "No license", "url": "https://example.org/n"},
            {"url": "https://example.org/broken"},
        ],
    )
    s.add_all(
        [
            cpu,
            exp("process-and-thread", os_lab, "panel", title="프로세스와 스레드", sort_order=100),
            exp("tcp-handshake", net, "url_journey", title="TCP 핸드셰이크"),
            exp("draft-one", os_lab, "panel", status="draft"),
            exp("db-draft", empty, "panel", status="draft"),
        ]
    )
    await s.flush()
    c1 = Concept(slug="round-robin", name="라운드 로빈", building_id=os_lab.id)
    c2 = Concept(slug="cpu-scheduling", name="CPU 스케줄링", building_id=os_lab.id)
    s.add_all([c1, c2])
    await s.flush()
    s.add_all(
        [
            ExperimentConcept(experiment_id=cpu.id, concept_id=c2.id),
            ExperimentConcept(experiment_id=cpu.id, concept_id=c1.id),
        ]
    )
    await s.commit()


# --- documents ------------------------------------------------------------------------------


async def test_docs_index_groups_published_by_building(env: CtrlEnv) -> None:
    await _seed(env)
    res = await env.client.get(DOCS)
    assert res.status_code == 200, res.text
    body = res.json()
    assert_matches_openapi(body, "LibraryIndexResponse")
    buildings = body["data"]["buildings"]
    # Buildings without a published experiment (db) are left out; sort_order decides.
    assert [b["slug"] for b in buildings] == ["network", "os"]
    os_docs = buildings[1]["docs"]
    assert [d["slug"] for d in os_docs] == ["cpu-scheduling", "process-and-thread"]
    assert os_docs[0] == {
        "slug": "cpu-scheduling",
        "title": "CPU 스케줄링 실험실",
        "type_key": "cpu_scheduler",
        "difficulty": 2,
        "is_flagship": True,
    }
    assert buildings[1]["color"] == "#F28C38"


async def test_docs_index_empty(env: CtrlEnv) -> None:
    res = await env.client.get(DOCS)
    assert res.status_code == 200
    assert res.json() == {"data": {"buildings": []}}


async def test_doc_detail(env: CtrlEnv) -> None:
    await _seed(env)
    res = await env.client.get(f"{DOCS}/cpu-scheduling")
    assert res.status_code == 200, res.text
    body = res.json()
    assert_matches_openapi(body, "LibraryDocResponse")
    doc = body["data"]
    assert doc["building_slug"] == "os" and doc["building_name"] == "운영체제 연구동"
    assert doc["content"].startswith("## 개념 소개")
    assert doc["sources"] == [
        {"title": "Scheduling", "url": "https://example.org/s", "license": "CC BY-SA 4.0"},
        {"title": "No license", "url": "https://example.org/n", "license": None},
    ]
    assert [c["slug"] for c in doc["concepts"]] == ["round-robin", "cpu-scheduling"]  # id order
    assert "config" not in doc


@pytest.mark.parametrize("slug", ["draft-one", "no-such-doc"])
async def test_doc_draft_or_missing_is_404(env: CtrlEnv, slug: str) -> None:
    await _seed(env)
    res = await env.client.get(f"{DOCS}/{slug}")
    assert res.status_code == 404
    assert res.json()["error"]["code"] == "NOT_FOUND"


async def test_doc_bad_slug_is_400(env: CtrlEnv) -> None:
    res = await env.client.get(f"{DOCS}/Bad_Slug")
    assert res.status_code == 400


# --- search ---------------------------------------------------------------------------------


Handler = Callable[[httpx2.Request], httpx2.Response]


def _fake_ai(handler: Handler) -> None:
    app.dependency_overrides[get_ai_client] = lambda: AiClient(
        transport=httpx2.MockTransport(handler)
    )


def _hit(slug: str, content: str, *, score: float = 0.03, building: str = "os") -> dict[str, Any]:
    return {
        "chunk_id": 1,
        "experiment_slug": slug,
        "experiment_title": f"{slug} 제목",
        "building_slug": building,
        "heading": "자주 하는 오해",
        "content": content,
        "score": score,
    }


def _ai_reply(mode: str, hits: list[dict[str, Any]]) -> dict[str, Any]:
    return {"data": {"mode": mode, "embed_model": "mock", "hits": hits}}


async def test_search_calls_ai_and_maps_sections(env: CtrlEnv) -> None:
    seen: list[httpx2.Request] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        seen.append(request)
        return httpx2.Response(
            200,
            json=_ai_reply(
                "hybrid",
                [
                    _hit("cpu-scheduling", '- **"RR은 항상 빠르다"** → [틀림](http://x)\n\n줄'),
                    _hit("context-switching", "가" * 500, score=0.016),
                ],
            ),
        )

    _fake_ai(handler)
    res = await env.client.get(
        SEARCH, params={"q": "  라운드   로빈 퀀텀 ", "building_slug": "os", "limit": 5}
    )
    assert res.status_code == 200, res.text
    body = res.json()
    assert_matches_openapi(body, "LibrarySearchResponse")
    data = body["data"]
    assert data["query"] == "라운드 로빈 퀀텀" and data["mode"] == "hybrid"
    first, second = data["results"]
    assert first == {
        "doc_slug": "cpu-scheduling",
        "title": "cpu-scheduling 제목",
        "building_slug": "os",
        "heading": "자주 하는 오해",
        "snippet": '"RR은 항상 빠르다" → 틀림 줄',
        "score": 0.03,
    }
    assert len(second["snippet"]) == 200 and second["snippet"].endswith("…")
    assert res.headers["X-RateLimit-Remaining"] == "29"

    [request] = seen
    assert request.url.path == "/ai/v1/internal/search"
    assert request.headers["X-Internal-Token"] == env.internal_token
    assert json.loads(request.content) == {
        "text": "라운드 로빈 퀀텀",
        "building_slug": "os",
        "limit": 5,
    }


async def test_search_keyword_mode_and_default_limit(env: CtrlEnv) -> None:
    payloads: list[dict[str, Any]] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        payloads.append(json.loads(request.content))
        return httpx2.Response(200, json=_ai_reply("keyword", []))

    _fake_ai(handler)
    res = await env.client.get(SEARCH, params={"q": "해시 충돌"})
    assert res.status_code == 200
    assert res.json() == {"data": {"query": "해시 충돌", "mode": "keyword", "results": []}}
    assert payloads == [{"text": "해시 충돌", "limit": 10}]


def _raise(exc: Exception) -> Handler:
    def handler(request: httpx2.Request) -> httpx2.Response:
        raise exc

    return handler


@pytest.mark.parametrize(
    "handler",
    [
        _raise(httpx2.ReadTimeout("slow")),
        _raise(httpx2.ConnectError("refused")),
        lambda request: httpx2.Response(503, json={"error": {"code": "AI_UNAVAILABLE"}}),
        lambda request: httpx2.Response(500, text="boom"),
        lambda request: httpx2.Response(403, json={"error": {"code": "FORBIDDEN"}}),
        lambda request: httpx2.Response(200, text="not json"),
        lambda request: httpx2.Response(200, json={"data": {"mode": "hybrid"}}),
    ],
    ids=["timeout", "connect", "503", "500", "403", "not-json", "bad-body"],
)
async def test_search_ai_failures_are_503(env: CtrlEnv, handler: Handler) -> None:
    _fake_ai(handler)
    res = await env.client.get(SEARCH, params={"q": "퀀텀"})
    assert res.status_code == 503
    assert res.json()["error"]["code"] == "AI_UNAVAILABLE"


async def test_search_unreachable_ai_service_is_503(
    env: CtrlEnv, monkeypatch: pytest.MonkeyPatch
) -> None:
    with socket.socket() as sock:  # a port nothing listens on
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    monkeypatch.setenv("AI_SERVICE_URL", f"http://127.0.0.1:{port}")
    get_settings.cache_clear()
    res = await env.client.get(SEARCH, params={"q": "퀀텀"})
    assert res.status_code == 503
    assert res.json()["error"]["code"] == "AI_UNAVAILABLE"


async def test_search_without_internal_token_is_503(
    env: CtrlEnv, monkeypatch: pytest.MonkeyPatch
) -> None:
    called = False

    def handler(request: httpx2.Request) -> httpx2.Response:
        nonlocal called
        called = True
        return httpx2.Response(200, json=_ai_reply("keyword", []))

    monkeypatch.setenv("INTERNAL_API_TOKEN", "")
    get_settings.cache_clear()
    _fake_ai(handler)
    res = await env.client.get(SEARCH, params={"q": "퀀텀"})
    assert res.status_code == 503 and not called


@pytest.mark.parametrize(
    "params",
    [
        {},
        {"q": ""},
        {"q": "   "},
        {"q": "가" * 101},
        {"q": "퀀텀", "limit": 21},
        {"q": "퀀텀", "limit": 0},
        {"q": "퀀텀", "building_slug": "OS!"},
    ],
)
async def test_search_validation(env: CtrlEnv, params: dict[str, Any]) -> None:
    _fake_ai(lambda request: httpx2.Response(200, json=_ai_reply("keyword", [])))
    res = await env.client.get(SEARCH, params=params)
    assert res.status_code == 400
    assert res.json()["error"]["code"] == "VALIDATION_FAILED"


async def test_search_query_limit_applies_after_collapsing_spaces(env: CtrlEnv) -> None:
    _fake_ai(lambda request: httpx2.Response(200, json=_ai_reply("keyword", [])))
    res = await env.client.get(SEARCH, params={"q": " ".join(["가"] * 50) + "     "})
    assert res.status_code == 200  # 99 chars after collapsing


async def test_search_rate_limit_per_ip(env: CtrlEnv, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LIBRARY_SEARCH_RATE_LIMIT_PER_MIN", "2")
    get_settings.cache_clear()
    _fake_ai(lambda request: httpx2.Response(200, json=_ai_reply("keyword", [])))
    codes = [(await env.client.get(SEARCH, params={"q": "퀀텀"})).status_code for _ in range(3)]
    assert codes == [200, 200, 429]
    res = await env.client.get(SEARCH, params={"q": "퀀텀"})
    assert res.json()["error"]["code"] == "RATE_LIMITED"
    assert int(res.headers["Retry-After"]) >= 1
    ip = env.client.headers["X-Forwarded-For"]
    assert int(await env.redis.get(f"rl:library_search:{ip}")) == 4
    # Another client IP has its own window.
    other = await env.client.get(
        SEARCH, params={"q": "퀀텀"}, headers={"X-Forwarded-For": "10.250.250.250"}
    )
    assert other.status_code == 200


async def test_search_rate_limit_zero_is_unlimited(
    env: CtrlEnv, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("LIBRARY_SEARCH_RATE_LIMIT_PER_MIN", "0")
    get_settings.cache_clear()
    _fake_ai(lambda request: httpx2.Response(200, json=_ai_reply("keyword", [])))
    for _ in range(5):
        res = await env.client.get(SEARCH, params={"q": "퀀텀"})
        assert res.status_code == 200
        assert "X-RateLimit-Remaining" not in res.headers


def test_snippet_rules() -> None:
    assert make_snippet("## 제목\n- 하나\n* 둘\n1. 셋\n> 인용") == "제목 하나 둘 셋 인용"
    assert make_snippet("```python\nx = 1\n```\n`코드` **굵게** ![그림](a.png)") == (
        "x = 1 코드 굵게 그림"
    )
    assert make_snippet("a\n\n\tb   c") == "a b c"
    # Parentheses inside a link destination (Wikipedia style) leave nothing behind.
    wiki = "https://en.wikipedia.org/wiki/Scheduling_(computing)"
    assert make_snippet(f"자료: [Scheduling]({wiki}) 참고") == "자료: Scheduling 참고"
    assert make_snippet("![도식](https://x.test/a_(b).png) 끝") == "도식 끝"
    cut = make_snippet("가나다 " * 100)
    assert len(cut) == 200 and cut.endswith("…")
    assert make_snippet("짧다") == "짧다"
