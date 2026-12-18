"""Tests for live mode using FakeOpenAIServer: streaming, retries, disconnect, tools."""

from __future__ import annotations

import json
import logging
import secrets
from typing import Any

import httpx
import pytest
from httpx import AsyncClient

from app import main as main_mod
from app.budget import read_budget_used
from app.config import get_settings, reset_settings_cache
from app.llm import LiveLLMClient
from app.redis_store import get_async_redis
from tests.fake_openai import FakeOpenAIServer
from tests.realsocket import serve_app_on_socket, wait_until


def _parse_sse(raw: str) -> list[tuple[str, dict[str, Any]]]:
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


async def _noop_sleep(_sec: float) -> None:
    return None


def _make_live_client(server: FakeOpenAIServer, *, max_retries: int = 2) -> LiveLLMClient:
    return LiveLLMClient(
        base_url="https://fake-gms.internal/v1",
        api_key=secrets.token_urlsafe(16),
        model="gpt-4o-mini",
        embed_model="text-embedding-3-small",
        embed_dim=1536,
        max_retries=max_retries,
        retry_base_delay_sec=0.0,
        sleep=_noop_sleep,
        http_client=server.make_http_client(),
    )


async def test_live_missing_config_returns_503_config_missing(
    api_client: AsyncClient,
    proxy_env: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("LLM_MODE", "live")
    reset_settings_cache()
    headers = {"X-Internal-Token": proxy_env["token"]}

    for method, path, body in (
        ("POST", "/internal/chat/stream", {"messages": [{"role": "user", "content": "hi"}]}),
        ("POST", "/internal/chat", {"messages": [{"role": "user", "content": "hi"}]}),
        ("GET", "/internal/embed", None),
        ("POST", "/internal/embed", {"texts": ["a"], "purpose": "content"}),
    ):
        resp = await api_client.request(method, path, headers=headers, json=body)
        assert resp.status_code == 503
        err = resp.json()["error"]
        assert err["code"] == "AI_UNAVAILABLE"
        assert err["details"]["reason"] == "config_missing"


async def test_live_stream_normal_and_retry_5xx_then_succeed(
    api_client: AsyncClient,
    proxy_env: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("LLM_MODE", "live")
    monkeypatch.setenv("AI_DAILY_BUDGET_TOKENS", "10000")
    reset_settings_cache()

    server = FakeOpenAIServer(
        chat_status=[502, 503, 200],
        stream_chunks=["안녕", "하세요", "!"],
    )
    monkeypatch.setattr(main_mod, "_client_factory", lambda _cfg: _make_live_client(server))
    headers = {"X-Internal-Token": proxy_env["token"]}

    resp = await api_client.post(
        "/internal/chat/stream",
        headers=headers,
        json={"messages": [{"role": "user", "content": "hello"}], "max_tokens": 200},
    )
    assert resp.status_code == 200
    assert len(server.requests) == 3  # 2 retries + 1 success
    events = _parse_sse(resp.text)
    assert events[0] == ("meta", {"model": "gpt-4o-mini", "ai_mode": "live"})
    assert "".join(d["text"] for n, d in events if n == "token") == "안녕하세요!"
    assert events[-1][0] == "done"
    done = events[-1][1]
    assert done["tokens_in"] == 11 and done["tokens_out"] == 7

    # Budget settled to actual 11 + 7 = 18 (not the reserved estimate)
    cfg = get_settings()
    assert await read_budget_used(get_async_redis(cfg), cfg) == 18


@pytest.mark.parametrize(
    ("status", "expected_reason", "expected_used"),
    [
        (500, "upstream_error", 0),
        ("connect_error", "upstream_error", 0),
        # L3: a timeout may mean the upstream already processed the prompt, so the input
        # estimate ("hi" -> 1 token) stays charged instead of a full refund.
        ("timeout", "timeout", 1),
    ],
)
async def test_live_stream_pre_first_token_failure_returns_503_and_refunds_budget(
    api_client: AsyncClient,
    proxy_env: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
    status: Any,
    expected_reason: str,
    expected_used: int,
) -> None:
    monkeypatch.setenv("LLM_MODE", "live")
    monkeypatch.setenv("AI_DAILY_BUDGET_TOKENS", "10000")
    reset_settings_cache()

    server = FakeOpenAIServer(chat_status=status)
    monkeypatch.setattr(main_mod, "_client_factory", lambda _cfg: _make_live_client(server))
    headers = {"X-Internal-Token": proxy_env["token"]}

    resp = await api_client.post(
        "/internal/chat/stream",
        headers=headers,
        json={"messages": [{"role": "user", "content": "hi"}], "max_tokens": 300},
    )
    assert resp.status_code == 503
    err = resp.json()["error"]
    assert err["code"] == "AI_UNAVAILABLE"
    assert err["details"]["reason"] == expected_reason
    assert len(server.requests) == 3  # 1 initial + 2 retries
    assert "fake-gms.internal" not in resp.text

    # Full refund on rejected/failed pre-stream calls; input estimate kept on timeout.
    cfg = get_settings()
    assert await read_budget_used(get_async_redis(cfg), cfg) == expected_used


async def test_live_stream_mid_stream_error_emits_sse_error_event_without_retry(
    api_client: AsyncClient,
    proxy_env: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("LLM_MODE", "live")
    monkeypatch.setenv("AI_DAILY_BUDGET_TOKENS", "10000")
    reset_settings_cache()

    server = FakeOpenAIServer(
        stream_chunks=["첫토큰", "두번째"],
        stream_fail_after_first=httpx.RemoteProtocolError("upstream dropped"),
    )
    monkeypatch.setattr(main_mod, "_client_factory", lambda _cfg: _make_live_client(server))
    headers = {"X-Internal-Token": proxy_env["token"]}

    resp = await api_client.post(
        "/internal/chat/stream",
        headers=headers,
        json={"messages": [{"role": "user", "content": "hi"}], "max_tokens": 200},
    )
    assert resp.status_code == 200
    assert len(server.requests) == 1  # NO retry after stream started
    events = _parse_sse(resp.text)
    assert [n for n, _ in events] == ["meta", "token", "error"]
    assert events[1][1] == {"text": "첫토큰"}
    assert events[2][1]["code"] == "AI_UNAVAILABLE"
    assert server.opened_streams[0].closed is True

    # Settled to partial tokens (input estimate + partial output), far below reserved 200+
    cfg = get_settings()
    used = await read_budget_used(get_async_redis(cfg), cfg)
    assert 0 < used < 50


async def test_live_stream_client_disconnect_closes_upstream_and_settles_budget(
    proxy_env: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    # Real socket (uvicorn) — ASGITransport buffers the whole body and never disconnects (M1).
    monkeypatch.setenv("LLM_MODE", "live")
    monkeypatch.setenv("AI_DAILY_BUDGET_TOKENS", "10000")
    reset_settings_cache()
    caplog.set_level(logging.INFO, logger="app.main")

    server = FakeOpenAIServer(
        stream_chunks=["첫번째토큰", "두번째토큰", "세번째토큰"],
        stream_after_first_delay_sec=0.5,
    )
    monkeypatch.setattr(main_mod, "_client_factory", lambda _cfg: _make_live_client(server))
    headers = {"X-Internal-Token": proxy_env["token"]}
    cfg = get_settings()
    redis = get_async_redis(cfg)

    async with serve_app_on_socket() as base_url, httpx.AsyncClient(base_url=base_url) as http:
        async with http.stream(
            "POST",
            "/internal/chat/stream",
            headers=headers,
            json={"messages": [{"role": "user", "content": "hi"}], "max_tokens": 500},
        ) as resp:
            assert resp.status_code == 200
            seen_first_token = False
            async for line in resp.aiter_lines():
                if line.startswith("data:") and "첫번째토큰" in line:
                    seen_first_token = True
                    break
            assert seen_first_token is True
        # Leaving the stream context closes the socket mid-stream.

        def disconnected_logs() -> list[logging.LogRecord]:
            return [
                r
                for r in caplog.records
                if getattr(r, "route", None) == "/internal/chat/stream"
                and getattr(r, "result", None) == "disconnected"
            ]

        assert await wait_until(lambda: len(disconnected_logs()) == 1)
        assert server.opened_streams[0].closed is True

    # Partial settlement: input estimate ("hi" -> 1) + first token ("첫번째토큰" -> 3); neither the
    # reservation (>= 501) nor the completed usage (11 + 7 = 18).
    assert await read_budget_used(redis, cfg) == 1 + 3
    assert not [r for r in caplog.records if getattr(r, "result", None) == "ok"]
    log = disconnected_logs()[0]
    assert log.tokens_in == 1 and log.tokens_out == 3  # type: ignore[attr-defined]


async def test_live_chat_forwards_tools_and_returns_tool_calls(
    api_client: AsyncClient,
    proxy_env: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("LLM_MODE", "live")
    monkeypatch.setenv("AI_DAILY_BUDGET_TOKENS", "10000")
    reset_settings_cache()

    tool_calls = [
        {
            "id": "call_123",
            "type": "function",
            "function": {"name": "get_wrong_answers", "arguments": '{"limit":5}'},
        }
    ]
    server = FakeOpenAIServer(chat_text="", chat_tool_calls=tool_calls)
    monkeypatch.setattr(main_mod, "_client_factory", lambda _cfg: _make_live_client(server))
    headers = {"X-Internal-Token": proxy_env["token"]}

    tools_spec = [
        {
            "type": "function",
            "function": {
                "name": "get_wrong_answers",
                "parameters": {"type": "object", "properties": {"limit": {"type": "integer"}}},
            },
        }
    ]
    resp = await api_client.post(
        "/internal/chat",
        headers=headers,
        json={
            "messages": [{"role": "user", "content": "최근 오답 확인해 줘"}],
            "max_tokens": 256,
            "tools": tools_spec,
            "tool_choice": "auto",
            "response_format": {"type": "json_object"},
        },
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["tool_calls"] == tool_calls
    assert body["tokens_in"] == 12 and body["tokens_out"] == 5

    # Verify tools / tool_choice / response_format were passed through verbatim
    sent_body = server.requests[0].body
    assert sent_body is not None
    assert sent_body["tools"] == tools_spec
    assert sent_body["tool_choice"] == "auto"
    assert sent_body["response_format"] == {"type": "json_object"}
