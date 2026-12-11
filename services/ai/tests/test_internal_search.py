"""`POST /ai/v1/internal/search` (F-LIB, D44(12), D45 M6): token, modes, budget, scope, limit."""

from __future__ import annotations

import asyncio
import secrets
from collections.abc import Iterator, Sequence
from pathlib import Path
from typing import Any

import anyio
import jsonschema
import pytest
import yaml
from fastapi.testclient import TestClient
from referencing import Registry, Resource
from referencing.jsonschema import DRAFT202012
from sqlalchemy import text
from sqlalchemy.exc import OperationalError
from tests.ta_helpers import CHUNKS, StubClient, TaEnv, chunk_vector

from app.llm.client import EmbedResult, LLMUnavailableError
from app.main import app
from app.routers import internal_search
from campus_common.config import get_settings
from campus_common.db import get_session_factory
from campus_common.redis import ai_budget_key, get_redis

URL = "/ai/v1/internal/search"
AI_OPENAPI_PATH = Path(__file__).resolve().parents[3] / "docs" / "openapi" / "ai.yaml"
LIVE_EMBED_MODEL = "text-embedding-test"
QUERY = "RR에서 퀀텀이 짧으면 문맥 교환"


def _validate(body: Any) -> None:
    spec = yaml.safe_load(AI_OPENAPI_PATH.read_text(encoding="utf-8"))
    resource = Resource.from_contents(spec, default_specification=DRAFT202012)
    registry = Registry().with_resource("urn:cs-campus:ai-openapi", resource)
    jsonschema.Draft202012Validator(
        {"$ref": "urn:cs-campus:ai-openapi#/components/schemas/ChunkSearchResponse"},
        registry=registry,
    ).validate(body)


class LiveStub(StubClient):
    """A live-mode client whose query embedding points at one seeded chunk."""

    def __init__(self, *, target: tuple[str, str, str], tokens: int = 7, **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self.target = target
        self.tokens = tokens

    @property
    def mode(self) -> Any:
        return "live"

    @property
    def embed_model(self) -> str:
        return LIVE_EMBED_MODEL

    async def embed(self, texts: Sequence[str]) -> EmbedResult:
        self.embeds += 1
        if self.on_embed is not None:
            await self.on_embed()
        if self.embed_error is not None:
            raise self.embed_error
        return EmbedResult(
            vectors=[chunk_vector(*self.target)], model=LIVE_EMBED_MODEL, tokens=self.tokens
        )


ROUND_ROBIN = next(c for c in CHUNKS if c[0] == "round-robin")


def _set(monkeypatch: pytest.MonkeyPatch, **env: str) -> None:
    for key, value in env.items():
        monkeypatch.setenv(key, value)
    get_settings.cache_clear()


@pytest.fixture
def token(monkeypatch: pytest.MonkeyPatch) -> Iterator[str]:
    value = secrets.token_urlsafe(24)
    _set(monkeypatch, INTERNAL_API_TOKEN=value)
    yield value
    get_settings.cache_clear()


def _use(monkeypatch: pytest.MonkeyPatch, client: StubClient) -> None:
    monkeypatch.setattr(internal_search, "get_llm_client", lambda settings=None: client)


async def _live_vectors(env: TaEnv) -> None:
    """Re-label the seeded chunks with the live model so the vector list can match them."""
    async with get_session_factory()() as session:
        await session.execute(
            text("UPDATE rag_chunks SET embed_model = :m"), {"m": LIVE_EMBED_MODEL}
        )
        await session.commit()


async def _search(env: TaEnv, token: str, **body: Any) -> Any:
    payload: dict[str, Any] = {"text": QUERY}
    payload.update(body)
    return await env.client.post(URL, json=payload, headers={"X-Internal-Token": token})


async def _budget(env: TaEnv) -> str | None:
    return await get_redis().get(ai_budget_key(env.day))


@pytest.mark.parametrize("headers", [{}, {"X-Internal-Token": "wrong"}])
def test_search_requires_internal_token(token: str, headers: dict[str, str]) -> None:
    response = TestClient(app).post(URL, json={"text": QUERY}, headers=headers)
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "FORBIDDEN"


async def test_mock_mode_is_keyword_with_building_slugs(ta_env: TaEnv, token: str) -> None:
    response = await _search(ta_env, token)
    assert response.status_code == 200, response.text
    body = response.json()
    _validate(body)
    data = body["data"]
    assert data["mode"] == "keyword"
    assert data["embed_model"] == "mock"
    assert data["hits"], "trigram should match the seeded Korean text"
    slugs = {h["experiment_slug"] for h in data["hits"]}
    assert "old-draft" not in slugs  # published only
    by_slug = {h["experiment_slug"]: h["building_slug"] for h in data["hits"]}
    assert by_slug.get("round-robin", "os") == "os"
    assert by_slug.get("tcp-handshake", "network") == "network"
    assert all(h["content"] and h["heading"] for h in data["hits"])
    # Mock mode spends nothing from the global budget.
    assert await _budget(ta_env) is None


async def test_live_mode_is_hybrid_and_settles_the_budget(
    ta_env: TaEnv, token: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    await _live_vectors(ta_env)
    client = LiveStub(target=ROUND_ROBIN, tokens=7)
    _use(monkeypatch, client)
    response = await _search(ta_env, token, text="  라운드 로빈과   퀀텀  ")
    assert response.status_code == 200, response.text
    _validate(response.json())
    data = response.json()["data"]
    assert data["mode"] == "hybrid"
    assert data["embed_model"] == LIVE_EMBED_MODEL
    assert data["hits"][0]["experiment_slug"] == "round-robin"  # the vector list's top
    assert client.embeds == 1 and client.closed
    # Reserved the estimate, settled to what the model reported.
    assert await _budget(ta_env) == "7"


async def test_live_budget_exceeded_is_keyword_without_embedding(
    ta_env: TaEnv, token: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    _set(monkeypatch, AI_DAILY_BUDGET_TOKENS="100")
    await get_redis().set(ai_budget_key(ta_env.day), 100)
    client = LiveStub(target=ROUND_ROBIN)
    _use(monkeypatch, client)
    response = await _search(ta_env, token)
    assert response.status_code == 200
    assert response.json()["data"]["mode"] == "keyword"
    assert response.json()["data"]["embed_model"] == LIVE_EMBED_MODEL
    assert client.embeds == 0
    assert await _budget(ta_env) == "100"


@pytest.mark.parametrize("failure", ["unavailable", "timeout"])
async def test_live_embedding_failure_is_keyword_and_refunded(
    ta_env: TaEnv, token: str, monkeypatch: pytest.MonkeyPatch, failure: str
) -> None:
    if failure == "unavailable":
        client = LiveStub(target=ROUND_ROBIN, embed_error=LLMUnavailableError())
    else:
        monkeypatch.setattr(internal_search, "EMBED_TIMEOUT_SEC", 0.05)

        async def slow() -> None:
            await asyncio.sleep(1)

        client = LiveStub(target=ROUND_ROBIN, on_embed=slow)
    _use(monkeypatch, client)
    response = await _search(ta_env, token)
    assert response.status_code == 200, response.text
    data = response.json()["data"]
    assert data["mode"] == "keyword"
    assert data["hits"], "trigram still answers"
    assert client.embeds == 1
    assert await _budget(ta_env) == "0"  # reservation refunded


class SlowCloseStub(LiveStub):
    """``aclose`` awaits once, so an unshielded close would be cut off by the cancellation."""

    async def aclose(self) -> None:
        await asyncio.sleep(0)
        self.closed = True


async def test_cancelled_embedding_refunds_and_closes(
    ta_env: TaEnv, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Core gave up mid-embedding: the reservation is still refunded and the client closed."""
    embedding = asyncio.Event()

    async def hang() -> None:
        embedding.set()
        await asyncio.Event().wait()

    client = SlowCloseStub(target=ROUND_ROBIN, on_embed=hang)
    _use(monkeypatch, client)
    async with anyio.create_task_group() as tg:
        tg.start_soon(internal_search._embed_query, get_settings(), QUERY)
        await embedding.wait()
        assert int(await _budget(ta_env) or 0) > 0  # reserved while embedding
        # anyio re-delivers the cancellation at every await until the scope exits, so only
        # shielded cleanup gets to finish.
        tg.cancel_scope.cancel()

    assert client.embeds == 1
    assert client.closed
    assert await _budget(ta_env) == "0"


async def test_missing_live_settings_is_keyword(
    ta_env: TaEnv, token: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    _set(monkeypatch, LLM_MODE="live", LLM_BASE_URL="", LLM_API_KEY="", LLM_MODEL="")
    response = await _search(ta_env, token)
    assert response.status_code == 200
    assert response.json()["data"]["mode"] == "keyword"


async def test_building_scope_and_unknown_building(
    ta_env: TaEnv, token: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    response = await _search(ta_env, token, text="RR과 SJF", building_slug="network")
    hits = response.json()["data"]["hits"]
    assert hits and {h["experiment_slug"] for h in hits} == {"tcp-handshake"}
    assert {h["building_slug"] for h in hits} == {"network"}

    client = LiveStub(target=ROUND_ROBIN)
    _use(monkeypatch, client)
    response = await _search(ta_env, token, building_slug="no-such-lab")
    assert response.status_code == 200
    assert response.json()["data"]["hits"] == []
    assert response.json()["data"]["mode"] == "keyword"  # no vector list was used
    assert client.embeds == 0  # nothing to search, nothing spent


async def test_limit_default_cap_and_validation(ta_env: TaEnv, token: str) -> None:
    assert len((await _search(ta_env, token, limit=1)).json()["data"]["hits"]) == 1
    for bad in ({"limit": 21}, {"limit": 0}, {"text": ""}, {"text": "가" * 501}):
        response = await _search(ta_env, token, **bad)
        assert response.status_code == 400, bad
        assert response.json()["error"]["code"] == "VALIDATION_FAILED"
    response = await _search(ta_env, token, text="   ")
    assert response.status_code == 400
    response = await _search(ta_env, token, building_slug="Not A Slug")
    assert response.status_code == 400


async def test_db_error_is_503(ta_env: TaEnv, token: str, monkeypatch: pytest.MonkeyPatch) -> None:
    async def broken(*_args: Any, **_kwargs: Any) -> Any:
        raise OperationalError("SELECT 1", {}, Exception("db down"))

    monkeypatch.setattr(internal_search, "search_chunks", broken)
    response = await _search(ta_env, token)
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "AI_UNAVAILABLE"
