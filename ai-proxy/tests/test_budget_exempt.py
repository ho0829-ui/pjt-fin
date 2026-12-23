"""``budget_exempt`` (admin requests): never refused by the daily budget, always counted."""

from __future__ import annotations

import json
from typing import Any

import pytest
from httpx import AsyncClient

from app.budget import AI_BUDGET_TTL_SEC, ai_budget_key, read_budget_used, reserve_budget
from app.config import get_settings, reset_settings_cache
from app.redis_store import get_async_redis

LIMIT = 1000
MESSAGES = [{"role": "user", "content": "교착 상태가 뭐예요?"}]
REQUESTS: list[tuple[str, dict[str, Any]]] = [
    ("/internal/embed", {"texts": ["교착 상태가 뭐예요?"], "purpose": "query"}),
    ("/internal/chat", {"messages": MESSAGES, "max_tokens": 64}),
    ("/internal/chat/stream", {"messages": MESSAGES, "max_tokens": 64}),
]


def _used_tokens(path: str, text: str) -> int:
    if path != "/internal/chat/stream":
        body = json.loads(text)
        return (
            body["tokens"] if path == "/internal/embed" else body["tokens_in"] + body["tokens_out"]
        )
    done = text.split("event: done\ndata: ")[1].split("\n")[0]
    return json.loads(done)["tokens_in"] + json.loads(done)["tokens_out"]


@pytest.mark.parametrize(("path", "body"), REQUESTS)
async def test_exempt_request_passes_a_full_budget_and_is_counted(
    api_client: AsyncClient,
    proxy_env: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
    path: str,
    body: dict[str, Any],
) -> None:
    monkeypatch.setenv("AI_DAILY_BUDGET_TOKENS", str(LIMIT))
    reset_settings_cache()
    cfg = get_settings()
    redis = get_async_redis(cfg)
    await redis.set(ai_budget_key(settings=cfg), str(LIMIT), ex=AI_BUDGET_TTL_SEC)
    headers = {"X-Internal-Token": proxy_env["token"]}

    for refused in (body, {**body, "budget_exempt": False}):
        res = await api_client.post(path, headers=headers, json=refused)
        assert res.status_code == 429
        assert res.json()["error"]["code"] == "AI_BUDGET_EXCEEDED"
        assert await read_budget_used(redis, cfg) == LIMIT

    res = await api_client.post(path, headers=headers, json={**body, "budget_exempt": True})
    assert res.status_code == 200
    tokens = _used_tokens(path, res.text)
    assert tokens > 0
    assert await read_budget_used(redis, cfg) == LIMIT + tokens

    # The next ordinary request is still refused.
    assert (await api_client.post(path, headers=headers, json=body)).status_code == 429


@pytest.mark.parametrize(("path", "body"), REQUESTS)
async def test_exempt_flag_must_be_a_boolean_and_needs_the_internal_token(
    api_client: AsyncClient,
    proxy_env: dict[str, str],
    path: str,
    body: dict[str, Any],
) -> None:
    headers = {"X-Internal-Token": proxy_env["token"]}
    for value in ("true", 1, None):
        res = await api_client.post(path, headers=headers, json={**body, "budget_exempt": value})
        assert res.status_code == 400
        assert res.json()["error"]["code"] == "VALIDATION_FAILED"
    res = await api_client.post(path, json={**body, "budget_exempt": True})
    assert res.status_code == 403


async def test_exempt_reservation_sets_ttl_and_mock_scenario_still_refuses(
    proxy_env: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("AI_DAILY_BUDGET_TOKENS", "10")
    reset_settings_cache()
    cfg = get_settings()
    redis = get_async_redis(cfg)
    assert await reserve_budget(redis, cfg, 50, exempt=True) is not None
    assert await reserve_budget(redis, cfg, 50, exempt=True) is not None
    assert await reserve_budget(redis, cfg, 50) is None
    assert await read_budget_used(redis, cfg) == 100
    assert 0 < await redis.ttl(ai_budget_key(settings=cfg)) <= AI_BUDGET_TTL_SEC

    # The scenario exists to show the "budget exceeded" screen, so it applies to everyone.
    monkeypatch.setenv("LLM_MOCK_SCENARIO", "budget_exceeded")
    reset_settings_cache()
    assert await reserve_budget(redis, get_settings(), 50, exempt=True) is None
