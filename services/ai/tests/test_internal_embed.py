"""`/ai/v1/internal/embed` (F-TA-2): internal token, limits, mock vectors, live errors."""

from __future__ import annotations

import logging
import math
from collections.abc import Iterator
from pathlib import Path

import jsonschema
import pytest
import yaml
from fastapi.testclient import TestClient
from pydantic import SecretStr
from referencing import Registry, Resource
from referencing.jsonschema import DRAFT202012
from tests.fake_openai import FakeOpenAIServer

from app.llm.client import DEFAULT_EMBED_DIM, LiveLLMClient
from app.main import app
from app.routers import internal
from campus_common import get_settings

URL = "/ai/v1/internal/embed"
TOKEN = "test-internal-token-embed-4b1d"
AI_OPENAPI_PATH = Path(__file__).resolve().parents[3] / "docs" / "openapi" / "ai.yaml"


def _validator(schema_name: str) -> jsonschema.Draft202012Validator:
    spec = yaml.safe_load(AI_OPENAPI_PATH.read_text(encoding="utf-8"))
    resource = Resource.from_contents(spec, default_specification=DRAFT202012)
    registry = Registry().with_resource("urn:cs-campus:ai-openapi", resource)
    return jsonschema.Draft202012Validator(
        {"$ref": f"urn:cs-campus:ai-openapi#/components/schemas/{schema_name}"},
        registry=registry,
    )


@pytest.fixture
def client(monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    monkeypatch.setenv("INTERNAL_API_TOKEN", TOKEN)
    monkeypatch.setenv("LLM_MODE", "mock")
    monkeypatch.setenv("LLM_MOCK_SCENARIO", "ok")
    monkeypatch.delenv("EMBED_DIM", raising=False)
    get_settings.cache_clear()
    try:
        yield TestClient(app)
    finally:
        get_settings.cache_clear()


def _auth(token: str = TOKEN) -> dict[str, str]:
    return {"X-Internal-Token": token}


@pytest.mark.parametrize("method", ["GET", "POST"])
@pytest.mark.parametrize("headers", [{}, {"X-Internal-Token": "wrong-token"}])
def test_embed_requires_internal_token(
    client: TestClient, method: str, headers: dict[str, str]
) -> None:
    response = client.request(method, URL, headers=headers, json={"texts": ["hi"]})
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "FORBIDDEN"


def test_embed_rejects_user_bearer_token(client: TestClient) -> None:
    response = client.post(URL, headers={"Authorization": f"Bearer {TOKEN}"}, json={"texts": ["a"]})
    assert response.status_code == 403


def test_embed_forbidden_when_server_token_unset(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("INTERNAL_API_TOKEN", "")
    get_settings.cache_clear()
    response = client.post(URL, headers=_auth(""), json={"texts": ["a"]})
    assert response.status_code == 403


@pytest.mark.parametrize(
    "body",
    [
        {"texts": []},
        {"texts": ["x"] * (internal.EMBED_MAX_TEXTS + 1)},
        {"texts": ["x" * (internal.EMBED_MAX_TEXT_CHARS + 1)]},
        {"texts": [""]},
        {"texts": ["x" * internal.EMBED_MAX_TEXT_CHARS] * 26},  # 104,000 chars > 100,000
        {"texts": ["ok"], "model": "other"},
        {},
    ],
    ids=["empty", "too-many", "too-long", "blank", "total-chars", "extra-field", "missing"],
)
def test_embed_limits_return_400_validation_failed(client: TestClient, body: object) -> None:
    response = client.post(URL, headers=_auth(), json=body)
    assert response.status_code == 400
    error = response.json()["error"]
    assert error["code"] == "VALIDATION_FAILED"
    assert error["details"]["errors"]


def test_embed_accepts_limits_exactly(client: TestClient) -> None:
    texts = ["가" * internal.EMBED_MAX_TEXT_CHARS] * 25  # 100,000 chars total
    response = client.post(URL, headers=_auth(), json={"texts": texts})
    assert response.status_code == 200
    assert len(response.json()["data"]["embeddings"]) == 25


def test_embed_mock_vectors_are_deterministic_1536(client: TestClient) -> None:
    texts = [
        "CPU 스케줄링 — 개념 소개\n\n준비 큐",
        "TCP 핸드셰이크",
        "CPU 스케줄링 — 개념 소개\n\n준비 큐",
    ]
    first = client.post(URL, headers=_auth(), json={"texts": texts})
    second = client.post(URL, headers=_auth(), json={"texts": texts[:1]})
    assert first.status_code == 200 and second.status_code == 200
    _validator("EmbedResponse").validate(first.json())

    data = first.json()["data"]
    assert data["model"] == "mock"
    assert data["dim"] == DEFAULT_EMBED_DIM == 1536
    assert data["tokens"] > 0
    vectors = data["embeddings"]
    assert len(vectors) == 3
    assert all(len(v) == 1536 for v in vectors)
    assert math.isclose(math.sqrt(sum(x * x for x in vectors[0])), 1.0, abs_tol=1e-6)
    assert vectors[0] == vectors[2] == second.json()["data"]["embeddings"][0]
    assert vectors[0] != vectors[1]


def test_embed_mock_succeeds_in_error_scenario(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    # The content pipeline is never blocked by UI-state mock scenarios (06-ai.md §0).
    monkeypatch.setenv("LLM_MOCK_SCENARIO", "budget_exceeded")
    get_settings.cache_clear()
    response = client.post(URL, headers=_auth(), json={"texts": ["a"]})
    assert response.status_code == 200


def test_get_embed_model_info(client: TestClient) -> None:
    response = client.get(URL, headers=_auth())
    assert response.status_code == 200
    _validator("EmbedModelInfoResponse").validate(response.json())
    assert response.json()["data"] == {"model": "mock", "dim": 1536, "ai_mode": "mock"}


def test_embed_logs_counts_not_texts(client: TestClient, caplog: pytest.LogCaptureFixture) -> None:
    secret_text = "본문-노출-금지-센티넬"
    with caplog.at_level(logging.INFO, logger="app.routers.internal"):
        response = client.post(URL, headers=_auth(), json={"texts": [secret_text]})
    assert response.status_code == 200
    assert "internal embed texts=1" in caplog.text
    assert secret_text not in caplog.text


def _live(server: FakeOpenAIServer) -> LiveLLMClient:
    return LiveLLMClient(
        base_url="https://fake-llm.test/v1",
        api_key=SecretStr("sk-test-not-real"),
        model="gpt-test",
        embed_model="text-embedding-3-small",
        max_retries=0,
        http_client=server.make_http_client(),
    )


def test_embed_live_uses_configured_model_name(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Provider echoes a dated name; rag_chunks must store the configured EMBED_MODEL.
    server = FakeOpenAIServer(embed_model="text-embedding-3-small-2026-01-01")
    monkeypatch.setattr(internal, "get_llm_client", lambda: _live(server))
    response = client.post(URL, headers=_auth(), json={"texts": ["a", "b"]})
    assert response.status_code == 200
    data = response.json()["data"]
    assert data["model"] == "text-embedding-3-small"
    assert len(data["embeddings"]) == 2 and len(data["embeddings"][0]) == 1536
    assert data["tokens"] == 8

    monkeypatch.setattr(internal, "get_llm_client", lambda: _live(FakeOpenAIServer()))
    info = client.get(URL, headers=_auth()).json()["data"]
    assert info == {"model": "text-embedding-3-small", "dim": 1536, "ai_mode": "live"}


def test_embed_live_dimension_mismatch_is_503(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    server = FakeOpenAIServer(embed_mode="reject_dimensions_return_3072")
    monkeypatch.setattr(internal, "get_llm_client", lambda: _live(server))
    response = client.post(URL, headers=_auth(), json={"texts": ["a"]})
    assert response.status_code == 503
    error = response.json()["error"]
    assert error["code"] == "AI_UNAVAILABLE"
    assert error["details"] == {"actual_dimensions": 3072, "expected_dimensions": 1536}


@pytest.mark.parametrize("status", [500, "connect_error", "timeout"])
def test_embed_live_upstream_failure_is_503(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, status: int | str
) -> None:
    server = FakeOpenAIServer(embed_status=status)  # type: ignore[arg-type]
    monkeypatch.setattr(internal, "get_llm_client", lambda: _live(server))
    response = client.post(URL, headers=_auth(), json={"texts": ["a"]})
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "AI_UNAVAILABLE"
    assert "sk-test-not-real" not in response.text
