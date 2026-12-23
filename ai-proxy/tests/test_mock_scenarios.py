"""Tests for the mock scenarios (ok, slow, error, stream_error, budget_exceeded)."""

from __future__ import annotations

import json
import logging
from typing import Any

import pytest
from httpx import AsyncClient

from app import main as main_mod
from app.budget import ai_budget_key
from app.config import get_settings, reset_settings_cache
from app.llm import MockLLMClient, estimate_tokens
from app.redis_store import get_async_redis


def parse_sse(raw: str) -> list[tuple[str, dict[str, Any]]]:
    events: list[tuple[str, dict[str, Any]]] = []
    for block in raw.strip().split("\n\n"):
        if not block.strip():
            continue
        ev_name = ""
        data_line = ""
        for line in block.splitlines():
            if line.startswith("event:"):
                ev_name = line.split(":", 1)[1].strip()
            elif line.startswith("data:"):
                data_line = line.split(":", 1)[1].strip()
        if ev_name:
            events.append((ev_name, json.loads(data_line)))
    return events


async def test_mock_ok_stream_chat_and_mock_reply_and_fixed_logs(
    api_client: AsyncClient,
    proxy_env: dict[str, str],
    caplog: pytest.LogCaptureFixture,
) -> None:
    headers = {"X-Internal-Token": proxy_env["token"]}
    secret_prompt = "프롬프트-비밀-센티넬-노출금지"

    with caplog.at_level(logging.INFO, logger="app.main"):
        r_stream = await api_client.post(
            "/internal/chat/stream",
            headers=headers,
            json={
                "messages": [{"role": "user", "content": secret_prompt}],
                "max_tokens": 128,
                "mock_reply": "정적 힌트 기반 조립 응답입니다.",
            },
        )
    assert r_stream.status_code == 200
    assert r_stream.headers["content-type"].startswith("text/event-stream")
    events = parse_sse(r_stream.text)
    assert events[0] == ("meta", {"model": "mock", "ai_mode": "mock"})
    tokens = "".join(data["text"] for name, data in events if name == "token")
    assert tokens == "정적 힌트 기반 조립 응답입니다."
    assert events[-1][0] == "done"
    done = events[-1][1]
    assert done["model"] == "mock"
    assert done["tokens_in"] > 0 and done["tokens_out"] > 0
    assert done["first_token_ms"] >= 0 and done["latency_ms"] >= done["first_token_ms"]

    # Fixed log fields recorded without prompt or response text
    ai_records = [r for r in caplog.records if getattr(r, "route", None) == "/internal/chat/stream"]
    assert len(ai_records) == 1
    rec = ai_records[0]
    assert getattr(rec, "result", None) == "ok"
    assert getattr(rec, "ai_mode", None) == "mock"
    assert getattr(rec, "first_token_ms", None) is not None
    assert secret_prompt not in caplog.text
    assert "정적 힌트 기반" not in caplog.text

    # Single-shot /internal/chat returns deterministic content and empty tool_calls
    r_chat = await api_client.post(
        "/internal/chat",
        headers=headers,
        json={"messages": [{"role": "user", "content": "CPU 스케줄링이 뭐야?"}], "max_tokens": 128},
    )
    assert r_chat.status_code == 200
    chat_body = r_chat.json()
    assert chat_body["model"] == "mock"
    assert chat_body["tool_calls"] == []
    assert "[목업 응답" in chat_body["content"]
    assert chat_body["tokens_in"] > 0 and chat_body["tokens_out"] > 0


async def test_mock_slow_scenario_invokes_slow_delays(
    api_client: AsyncClient,
    proxy_env: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("LLM_MOCK_SCENARIO", "slow")
    reset_settings_cache()
    recorded_sleeps: list[float] = []

    async def _fake_sleep(sec: float) -> None:
        recorded_sleeps.append(sec)

    monkeypatch.setattr(
        main_mod,
        "_client_factory",
        lambda cfg: MockLLMClient(scenario=cfg.llm_mock_scenario, sleep=_fake_sleep),
    )

    headers = {"X-Internal-Token": proxy_env["token"]}
    r_stream = await api_client.post(
        "/internal/chat/stream",
        headers=headers,
        json={
            "messages": [{"role": "user", "content": "slow test"}],
            "max_tokens": 64,
            "mock_reply": "하나둘셋넷다섯여섯일곱여덟",
        },
    )
    assert r_stream.status_code == 200
    assert recorded_sleeps[0] == 3.0
    assert any(s == 0.3 for s in recorded_sleeps[1:])

    recorded_sleeps.clear()
    r_chat = await api_client.post(
        "/internal/chat",
        headers=headers,
        json={"messages": [{"role": "user", "content": "slow chat"}]},
    )
    assert r_chat.status_code == 200
    assert recorded_sleeps == [3.0]


async def test_mock_error_scenario(
    api_client: AsyncClient,
    proxy_env: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("LLM_MOCK_SCENARIO", "error")
    reset_settings_cache()
    headers = {"X-Internal-Token": proxy_env["token"]}

    for path, body in (
        ("/internal/chat/stream", {"messages": [{"role": "user", "content": "hi"}]}),
        ("/internal/chat", {"messages": [{"role": "user", "content": "hi"}]}),
        ("/internal/embed", {"texts": ["query"], "purpose": "query"}),
    ):
        resp = await api_client.post(path, headers=headers, json=body)
        assert resp.status_code == 503
        err = resp.json()["error"]
        assert err["code"] == "AI_UNAVAILABLE"
        assert err["details"]["reason"] == "upstream_error"

    # Content embed still succeeds in error scenario
    r_content = await api_client.post(
        "/internal/embed",
        headers=headers,
        json={"texts": ["chunk"], "purpose": "content"},
    )
    assert r_content.status_code == 200


async def test_mock_budget_exceeded_returns_429_without_touching_redis(
    api_client: AsyncClient,
    proxy_env: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("LLM_MOCK_SCENARIO", "budget_exceeded")
    reset_settings_cache()
    cfg = get_settings()
    redis = get_async_redis(cfg)
    headers = {"X-Internal-Token": proxy_env["token"]}

    for path, body in (
        ("/internal/chat/stream", {"messages": [{"role": "user", "content": "hi"}]}),
        ("/internal/chat", {"messages": [{"role": "user", "content": "hi"}]}),
        ("/internal/embed", {"texts": ["q"], "purpose": "query"}),
    ):
        resp = await api_client.post(path, headers=headers, json=body)
        assert resp.status_code == 429
        assert resp.json()["error"]["code"] == "AI_BUDGET_EXCEEDED"

    # Redis budget key was never created/modified
    assert await redis.exists(ai_budget_key(settings=cfg)) == 0

    # Content embed still succeeds
    r_content = await api_client.post(
        "/internal/embed",
        headers=headers,
        json={"texts": ["chunk"], "purpose": "content"},
    )
    assert r_content.status_code == 200


async def test_mock_stream_error_scenario_breaks_stream_after_tokens(
    api_client: AsyncClient,
    proxy_env: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    monkeypatch.setenv("LLM_MOCK_SCENARIO", "stream_error")
    reset_settings_cache()
    cfg = get_settings()
    assert cfg.llm_mock_scenario == "stream_error"
    redis = get_async_redis(cfg)
    headers = {"X-Internal-Token": proxy_env["token"]}

    # Query embedding (RAG search) and single-shot chat (advisor) still succeed.
    r_embed = await api_client.post(
        "/internal/embed", headers=headers, json={"texts": ["질문"], "purpose": "query"}
    )
    assert r_embed.status_code == 200
    r_chat = await api_client.post(
        "/internal/chat",
        headers=headers,
        json={"messages": [{"role": "user", "content": "hi"}], "max_tokens": 64},
    )
    assert r_chat.status_code == 200
    budget_before = int(await redis.get(ai_budget_key(settings=cfg)) or 0)

    reply = "가나다라마바사아자차카타파하" * 3  # 42 chars -> 7 chunks of 6
    with caplog.at_level(logging.INFO, logger="app.main"):
        resp = await api_client.post(
            "/internal/chat/stream",
            headers=headers,
            json={
                "messages": [{"role": "user", "content": "hi"}],
                "max_tokens": 128,
                "mock_reply": reply,
            },
        )
    # The stream starts normally (HTTP 200 SSE), so the failure is mid-answer, not pre-stream.
    assert resp.status_code == 200
    events = parse_sse(resp.text)
    names = [name for name, _ in events]
    assert names[0] == "meta"
    assert names.count("token") == 3
    assert names[-1] == "error"
    assert "done" not in names
    assert events[-1][1]["code"] == "AI_UNAVAILABLE"
    assert "끊겼" in events[-1][1]["message"]
    tokens = "".join(data["text"] for name, data in events if name == "token")
    assert tokens == reply[:18]

    # Partial usage settled (input + received output, not the reserved max_tokens), and the call
    # is logged as an error.
    used = int(await redis.get(ai_budget_key(settings=cfg)) or 0) - budget_before
    assert used == estimate_tokens("hi") + estimate_tokens(reply[:18])
    assert 0 < used < 50
    records = [r for r in caplog.records if getattr(r, "route", None) == "/internal/chat/stream"]
    assert [getattr(r, "result", None) for r in records] == ["error"]


async def test_mock_without_mock_reply_never_echoes_prompt(
    api_client: AsyncClient,
    proxy_env: dict[str, str],
) -> None:
    """Django in live mode sends no mock_reply; the assembled prompt must not reach the answer."""
    headers = {"X-Internal-Token": proxy_env["token"]}
    replies: set[str] = set()
    for prompt in ("<<자료-abc123>>\n내부 자료 센티넬\n<</자료-abc123>>", "다른 질문", " "):
        body = {"messages": [{"role": "user", "content": prompt}], "max_tokens": 128}
        r_chat = await api_client.post("/internal/chat", headers=headers, json=body)
        assert r_chat.status_code == 200
        replies.add(r_chat.json()["content"])
        r_stream = await api_client.post("/internal/chat/stream", headers=headers, json=body)
        assert r_stream.status_code == 200
        events = parse_sse(r_stream.text)
        assert events[-1][0] == "done"
        replies.add("".join(data["text"] for name, data in events if name == "token"))
    assert len(replies) == 1  # one fixed sentence whatever the prompt is
    reply = replies.pop()
    assert reply.startswith("[목업 응답]")
    assert not any(part in reply for part in ("<<", "자료-", "센티넬", "질문"))


async def test_mock_stream_error_client_unit_yields_then_raises() -> None:
    from app.errors import AIUnavailableError

    client = MockLLMClient(scenario="stream_error", ok_chunk_delay_sec=0)
    got: list[str] = []
    with pytest.raises(AIUnavailableError):
        async for chunk in client.stream_chat(
            [{"role": "user", "content": "x"}], mock_reply="a" * 60
        ):
            assert not chunk.done
            got.append(chunk.text)
    assert got == ["aaaaaa"] * 3

    # Empty reply: nothing to send, so it fails before the first chunk (pre-stream 503 path).
    with pytest.raises(AIUnavailableError):
        async for _ in client.stream_chat([{"role": "user", "content": "x"}], mock_reply=""):
            pass
