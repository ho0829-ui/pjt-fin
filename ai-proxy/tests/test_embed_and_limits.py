"""Tests for /internal/embed input bounds (64, 4000, 100000), determinism, and live dim check."""

from __future__ import annotations

import math
import secrets

import pytest
from httpx import AsyncClient

from app import main as main_mod
from app.config import reset_settings_cache
from app.llm import LiveLLMClient
from app.schemas import EMBED_MAX_TEXT_CHARS, EMBED_MAX_TEXTS, EMBED_MAX_TOTAL_CHARS
from tests.fake_openai import FakeOpenAIServer


async def _noop_sleep(_sec: float) -> None:
    return None


def _make_live(server: FakeOpenAIServer) -> LiveLLMClient:
    return LiveLLMClient(
        base_url="https://fake-gms.internal/v1",
        api_key=secrets.token_urlsafe(16),
        model="gpt-4o-mini",
        embed_model="text-embedding-3-small",
        embed_dim=1536,
        max_retries=0,
        retry_base_delay_sec=0.0,
        sleep=_noop_sleep,
        http_client=server.make_http_client(),
    )


async def test_embed_get_and_mock_vectors_deterministic(
    api_client: AsyncClient,
    proxy_env: dict[str, str],
) -> None:
    headers = {"X-Internal-Token": proxy_env["token"]}
    r_info = await api_client.get("/internal/embed", headers=headers)
    assert r_info.status_code == 200
    assert r_info.json() == {"model": "mock", "dim": 1536, "ai_mode": "mock"}

    r1 = await api_client.post(
        "/internal/embed",
        headers=headers,
        json={"texts": ["CPU 스케줄링", "TCP 핸드셰이크", "CPU 스케줄링"], "purpose": "content"},
    )
    assert r1.status_code == 200
    data = r1.json()
    assert data["model"] == "mock" and data["dim"] == 1536 and data["tokens"] > 0
    vecs = data["vectors"]
    assert len(vecs) == 3 and all(len(v) == 1536 for v in vecs)
    assert math.isclose(math.sqrt(sum(x * x for x in vecs[0])), 1.0, abs_tol=1e-6)
    assert vecs[0] == vecs[2] and vecs[0] != vecs[1]


async def test_embed_exact_limits_pass_and_plus_one_returns_400(
    api_client: AsyncClient,
    proxy_env: dict[str, str],
) -> None:
    headers = {"X-Internal-Token": proxy_env["token"]}

    # Exactly 64 texts -> 200
    assert (
        await api_client.post(
            "/internal/embed",
            headers=headers,
            json={"texts": ["a"] * EMBED_MAX_TEXTS, "purpose": "content"},
        )
    ).status_code == 200

    # 65 texts -> 400 VALIDATION_FAILED
    r_65 = await api_client.post(
        "/internal/embed",
        headers=headers,
        json={"texts": ["a"] * (EMBED_MAX_TEXTS + 1), "purpose": "content"},
    )
    assert r_65.status_code == 400 and r_65.json()["error"]["code"] == "VALIDATION_FAILED"

    # Exactly 4,000 chars -> 200; 4,001 chars -> 400
    assert (
        await api_client.post(
            "/internal/embed",
            headers=headers,
            json={"texts": ["가" * EMBED_MAX_TEXT_CHARS], "purpose": "content"},
        )
    ).status_code == 200
    r_4001 = await api_client.post(
        "/internal/embed",
        headers=headers,
        json={"texts": ["가" * (EMBED_MAX_TEXT_CHARS + 1)], "purpose": "content"},
    )
    assert r_4001.status_code == 400 and r_4001.json()["error"]["code"] == "VALIDATION_FAILED"

    # Exactly 100,000 total chars (25 * 4000) -> 200; 100,001 chars -> 400
    exact_100k = ["x" * EMBED_MAX_TEXT_CHARS] * (EMBED_MAX_TOTAL_CHARS // EMBED_MAX_TEXT_CHARS)
    assert (
        await api_client.post(
            "/internal/embed",
            headers=headers,
            json={"texts": exact_100k, "purpose": "content"},
        )
    ).status_code == 200
    over_100k = [*exact_100k, "y"]
    r_over = await api_client.post(
        "/internal/embed",
        headers=headers,
        json={"texts": over_100k, "purpose": "content"},
    )
    assert r_over.status_code == 400 and r_over.json()["error"]["code"] == "VALIDATION_FAILED"


async def test_embed_live_dimension_mismatch_returns_503_and_fallback_works(
    api_client: AsyncClient,
    proxy_env: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("LLM_MODE", "live")
    monkeypatch.setenv("EMBED_MODEL", "text-embedding-3-small")
    reset_settings_cache()
    headers = {"X-Internal-Token": proxy_env["token"]}

    # 1. Server rejects dimensions param and returns 3072 -> 503 dimension_mismatch
    server_bad = FakeOpenAIServer(embed_mode="reject_dimensions_return_3072")
    monkeypatch.setattr(main_mod, "_client_factory", lambda _cfg: _make_live(server_bad))
    r_bad = await api_client.post(
        "/internal/embed",
        headers=headers,
        json={"texts": ["hello"], "purpose": "content"},
    )
    assert r_bad.status_code == 503
    err = r_bad.json()["error"]
    assert err["code"] == "AI_UNAVAILABLE"
    assert err["details"] == {
        "reason": "dimension_mismatch",
        "expected_dimensions": 1536,
        "actual_dimensions": 3072,
    }

    # 2. Server rejects dimensions param and returns 1536 -> 200 OK
    server_ok = FakeOpenAIServer(embed_mode="reject_dimensions_return_1536")
    monkeypatch.setattr(main_mod, "_client_factory", lambda _cfg: _make_live(server_ok))
    r_ok = await api_client.post(
        "/internal/embed",
        headers=headers,
        json={"texts": ["hello"], "purpose": "content"},
    )
    assert r_ok.status_code == 200
    assert r_ok.json()["dim"] == 1536 and r_ok.json()["model"] == "text-embedding-3-small"
