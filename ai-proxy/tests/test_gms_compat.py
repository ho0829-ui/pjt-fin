"""GMS compatibility (D61 보강): /models fallback, reasoning models, reasoning_effort,
completion headroom, upstream error classification and embedding dimensions."""

from __future__ import annotations

import json
import logging
import secrets
from typing import Any

import pytest
from httpx import AsyncClient

from app import main as main_mod
from app.budget import read_budget_used
from app.check import CHECK_CHAT_MAX_TOKENS, run_llm_check
from app.config import (
    DEFAULT_REASONING_EFFORT,
    DEFAULT_REASONING_HEADROOM_TOKENS,
    get_settings,
    load_settings,
    reset_settings_cache,
)
from app.llm import LiveLLMClient, build_llm_client, get_process_compat
from app.redis_store import get_async_redis
from tests.fake_openai import (
    UPSTREAM_SECRET_MESSAGE,
    FakeOpenAIServer,
    gms_error_body,
    openai_error_body,
)

MODEL_NAME = "gms-chat-model-name"


async def _noop_sleep(_sec: float) -> None:
    return None


def _live(
    server: FakeOpenAIServer,
    *,
    reasoning_effort: str = DEFAULT_REASONING_EFFORT,
    headroom: int = DEFAULT_REASONING_HEADROOM_TOKENS,
    embed_model: str = "text-embedding-3-large",
    max_retries: int = 0,
) -> LiveLLMClient:
    return LiveLLMClient(
        base_url="https://fake-gms.internal/v1",
        api_key=secrets.token_urlsafe(16),
        model=MODEL_NAME,
        embed_model=embed_model,
        embed_dim=1536,
        reasoning_effort=reasoning_effort,
        reasoning_headroom_tokens=headroom,
        max_retries=max_retries,
        retry_base_delay_sec=0.0,
        sleep=_noop_sleep,
        http_client=server.make_http_client(),
    )


def _chat_bodies(server: FakeOpenAIServer) -> list[dict[str, Any]]:
    return [
        r.body or {}
        for r in server.requests
        if r.method == "POST" and r.path.endswith("/chat/completions")
    ]


def _parse_sse(raw: str) -> list[tuple[str, dict[str, Any]]]:
    events: list[tuple[str, dict[str, Any]]] = []
    for block in raw.strip().split("\n\n"):
        name, data = "", ""
        for line in block.splitlines():
            if line.startswith("event:"):
                name = line.split(":", 1)[1].strip()
            elif line.startswith("data:"):
                data = line.split(":", 1)[1].strip()
        if name:
            events.append((name, json.loads(data)))
    return events


@pytest.fixture
def live_env(proxy_env: dict[str, str], monkeypatch: pytest.MonkeyPatch) -> dict[str, str]:
    monkeypatch.setenv("LLM_MODE", "live")
    monkeypatch.setenv("LLM_BASE_URL", "https://fake-gms.internal/v1")
    monkeypatch.setenv("LLM_API_KEY", secrets.token_urlsafe(16))
    monkeypatch.setenv("LLM_MODEL", MODEL_NAME)
    monkeypatch.setenv("EMBED_MODEL", "text-embedding-3-large")
    monkeypatch.setenv("AI_DAILY_BUDGET_TOKENS", "100000")
    reset_settings_cache()
    return proxy_env


# --- config ---------------------------------------------------------------------------------


def test_reasoning_settings_defaults_and_validation(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("LLM_REASONING_EFFORT", raising=False)
    monkeypatch.delenv("LLM_REASONING_HEADROOM_TOKENS", raising=False)
    cfg = load_settings()
    assert cfg.llm_reasoning_effort == "none"
    assert cfg.llm_reasoning_headroom_tokens == 1024

    for value in ("", "none", "low", "medium", "high", "xhigh", " LOW "):
        monkeypatch.setenv("LLM_REASONING_EFFORT", value)
        assert load_settings().llm_reasoning_effort == value.strip().lower()

    monkeypatch.setenv("LLM_REASONING_EFFORT", "minimal")
    with pytest.raises(ValueError, match="LLM_REASONING_EFFORT"):
        load_settings()
    monkeypatch.setenv("LLM_REASONING_EFFORT", "none")

    for ok in ("0", "8192"):
        monkeypatch.setenv("LLM_REASONING_HEADROOM_TOKENS", ok)
        assert load_settings().llm_reasoning_headroom_tokens == int(ok)
    for bad in ("-1", "8193", "abc"):
        monkeypatch.setenv("LLM_REASONING_HEADROOM_TOKENS", bad)
        with pytest.raises(ValueError, match="LLM_REASONING_HEADROOM_TOKENS"):
            load_settings()


async def test_build_llm_client_passes_reasoning_settings(
    live_env: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("LLM_REASONING_EFFORT", "low")
    monkeypatch.setenv("LLM_REASONING_HEADROOM_TOKENS", "300")
    reset_settings_cache()
    client = build_llm_client(get_settings())
    try:
        assert isinstance(client, LiveLLMClient)
        assert client.effective_reasoning_effort() == "low"
        assert client.completion_headroom() == 300
        # N1: until reasoning_effort is confirmed by a successful call, a rejection fallback
        # could resend without "none", so the reservation keeps the headroom.
        assert client.completion_headroom("none") == 300
        get_process_compat().reasoning_effort_confirmed = True
        assert client.completion_headroom("none") == 0
        assert client.completion_headroom("high") == 300
    finally:
        await client.aclose()


# --- connection check: /models fallback -------------------------------------------------------


async def test_connection_check_falls_back_to_chat_when_models_returns_gms_500(
    live_env: dict[str, str],
) -> None:
    server = FakeOpenAIServer(
        models_status=500,
        models_error_body=gms_error_body(500, wrapped=False),
    )
    client = _live(server)
    try:
        result = await run_llm_check(get_settings(), client=client)
    finally:
        await client.aclose()

    connection = next(c for c in result.checks if c.name == "connection")
    assert connection.ok is True
    assert connection.detail == "모델 목록 미지원 → 최소 채팅으로 확인"
    assert client.last_ping_method == "chat"
    assert server.requests[0].path.endswith("/models")
    assert server.requests[1].path.endswith("/chat/completions")
    assert result.ok is True


@pytest.mark.parametrize("status", [401, 403])
async def test_connection_check_auth_failure_does_not_fall_back(
    live_env: dict[str, str], status: int
) -> None:
    server = FakeOpenAIServer(
        models_status=status,
        models_error_body=gms_error_body(status, code="invalid_api_key"),
    )
    client = _live(server)
    try:
        result = await run_llm_check(get_settings(), client=client)
    finally:
        await client.aclose()

    connection = next(c for c in result.checks if c.name == "connection")
    assert connection.ok is False
    assert connection.reason == "auth"
    assert "reason=auth" in connection.detail
    assert len([r for r in server.requests if r.path.endswith("/models")]) == 1
    # The connection item itself made no chat fallback request.
    assert server.requests[1].path.endswith("/chat/completions")  # = chat check, not ping
    serialized = json.dumps(result.model_dump(mode="json"), ensure_ascii=False)
    assert UPSTREAM_SECRET_MESSAGE not in serialized


# --- reasoning-model emulation in the check ---------------------------------------------------


async def test_check_uses_256_cap_so_reasoning_model_returns_content(
    live_env: dict[str, str],
) -> None:
    # effort omitted + no headroom: exactly like the live probe where a 16-token cap was eaten
    # entirely by reasoning. 256 leaves room for content after 64 reasoning tokens.
    server = FakeOpenAIServer(chat_reasoning_tokens=64, models_status=500)
    client = _live(server, reasoning_effort="", headroom=0)
    try:
        result = await run_llm_check(get_settings(), client=client)
    finally:
        await client.aclose()

    by_name = {c.name: c for c in result.checks}
    assert by_name["chat"].ok is True
    assert by_name["chat"].reasoning_tokens == 64
    assert "reasoning_tokens=64" in by_name["chat"].detail
    assert by_name["streaming"].ok is True
    assert by_name["streaming"].reasoning_tokens == 64
    bodies = _chat_bodies(server)
    # [ping fallback, chat check, streaming check]
    assert [b.get("max_completion_tokens") for b in bodies[1:]] == [CHECK_CHAT_MAX_TOKENS] * 2
    assert all("reasoning_effort" not in b for b in bodies)


async def test_check_fails_when_reasoning_consumes_whole_cap(live_env: dict[str, str]) -> None:
    server = FakeOpenAIServer(chat_reasoning_tokens=10_000)
    client = _live(server, reasoning_effort="", headroom=0)
    try:
        result = await run_llm_check(get_settings(), client=client)
    finally:
        await client.aclose()

    by_name = {c.name: c for c in result.checks}
    assert by_name["chat"].ok is False
    assert by_name["chat"].reasoning_tokens == CHECK_CHAT_MAX_TOKENS
    assert "비어 있습니다" in by_name["chat"].detail
    assert by_name["streaming"].ok is False
    assert by_name["streaming"].reasoning_tokens == CHECK_CHAT_MAX_TOKENS
    assert result.ok is False


# --- reasoning_effort -------------------------------------------------------------------------


async def test_default_effort_none_is_sent_without_headroom(
    api_client: AsyncClient, live_env: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    server = FakeOpenAIServer(chat_reasoning_tokens=500)
    monkeypatch.setattr(main_mod, "_client_factory", lambda _cfg: _live(server))
    headers = {"X-Internal-Token": live_env["token"]}

    r_chat = await api_client.post(
        "/internal/chat",
        headers=headers,
        json={"messages": [{"role": "user", "content": "hi"}], "max_tokens": 100},
    )
    assert r_chat.status_code == 200
    assert r_chat.json()["reasoning_tokens"] == 0  # none -> fake spends no reasoning

    r_stream = await api_client.post(
        "/internal/chat/stream",
        headers=headers,
        json={"messages": [{"role": "user", "content": "hi"}], "max_tokens": 500},
    )
    assert r_stream.status_code == 200
    done = _parse_sse(r_stream.text)[-1]
    assert done[0] == "done" and done[1]["reasoning_tokens"] == 0

    bodies = _chat_bodies(server)
    assert [b["reasoning_effort"] for b in bodies] == ["none", "none"]
    assert [b["max_completion_tokens"] for b in bodies] == [100, 500]


async def test_effort_override_adds_headroom_to_cap_and_reservation_then_settles_actual(
    api_client: AsyncClient, live_env: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    server = FakeOpenAIServer(chat_reasoning_tokens=40)
    monkeypatch.setattr(main_mod, "_client_factory", lambda _cfg: _live(server, headroom=1024))
    reserved: list[int] = []
    real_reserve = main_mod.reserve_budget

    async def spy_reserve(redis: Any, cfg: Any, amount: int) -> Any:
        reserved.append(amount)
        return await real_reserve(redis, cfg, amount)

    monkeypatch.setattr(main_mod, "reserve_budget", spy_reserve)
    headers = {"X-Internal-Token": live_env["token"]}
    messages = [{"role": "user", "content": "오답 원인을 분석해 줘"}]

    resp = await api_client.post(
        "/internal/chat",
        headers=headers,
        json={"messages": messages, "max_tokens": 200, "reasoning_effort": "low"},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["reasoning_tokens"] == 40
    assert body["tokens_out"] == 5 + 40

    sent = _chat_bodies(server)[0]
    assert sent["reasoning_effort"] == "low"
    assert sent["max_completion_tokens"] == 200 + 1024

    from app.llm import estimate_messages_tokens

    assert reserved == [estimate_messages_tokens(messages) + 200 + 1024]
    cfg = get_settings()
    # Settled to actual usage (12 in + 45 out), not the reserved estimate.
    assert await read_budget_used(get_async_redis(cfg), cfg) == 12 + 45


async def test_stream_with_reasoning_effort_reports_reasoning_tokens(
    api_client: AsyncClient, live_env: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    server = FakeOpenAIServer(chat_reasoning_tokens=30)
    monkeypatch.setattr(
        main_mod, "_client_factory", lambda _cfg: _live(server, reasoning_effort="medium")
    )
    reserved: list[int] = []
    real_reserve = main_mod.reserve_budget

    async def spy_reserve(redis: Any, cfg: Any, amount: int) -> Any:
        reserved.append(amount)
        return await real_reserve(redis, cfg, amount)

    monkeypatch.setattr(main_mod, "reserve_budget", spy_reserve)
    resp = await api_client.post(
        "/internal/chat/stream",
        headers={"X-Internal-Token": live_env["token"]},
        json={"messages": [{"role": "user", "content": "hi"}], "max_tokens": 300},
    )
    assert resp.status_code == 200
    done = _parse_sse(resp.text)[-1][1]
    assert done["reasoning_tokens"] == 30
    assert done["tokens_out"] == 7 + 30
    sent = _chat_bodies(server)[0]
    assert sent["reasoning_effort"] == "medium"
    assert sent["max_completion_tokens"] == 300 + DEFAULT_REASONING_HEADROOM_TOKENS
    assert reserved[0] >= 300 + DEFAULT_REASONING_HEADROOM_TOKENS
    cfg = get_settings()
    assert await read_budget_used(get_async_redis(cfg), cfg) == 11 + 37


@pytest.mark.parametrize("reject_code", ["unsupported_parameter", "unsupported_value"])
async def test_reasoning_effort_rejection_falls_back_once_then_omits(
    live_env: dict[str, str],
    caplog: pytest.LogCaptureFixture,
    reject_code: str,
) -> None:
    server = FakeOpenAIServer(
        reject_reasoning_effort=True,
        reject_reasoning_effort_code=reject_code,
    )
    caplog.set_level(logging.INFO)

    first = _live(server)
    try:
        result = await first.chat([{"role": "user", "content": "hi"}], max_tokens=50)
        assert result.content == "pong"
    finally:
        await first.aclose()

    # A new client (as built per request) in the same process no longer sends the param.
    second = _live(server)
    try:
        chunks = [c async for c in second.stream_chat([{"role": "user", "content": "hi"}])]
        assert "".join(c.text for c in chunks) == "안녕하세요!"
    finally:
        await second.aclose()

    bodies = _chat_bodies(server)
    assert ["reasoning_effort" in b for b in bodies] == [True, False, False]
    # Without an explicit "none" the cap gets reasoning headroom.
    assert bodies[1]["max_completion_tokens"] == 50 + DEFAULT_REASONING_HEADROOM_TOKENS
    rejection_logs = [r for r in caplog.records if "rejected reasoning_effort" in r.getMessage()]
    assert len(rejection_logs) == 1
    assert UPSTREAM_SECRET_MESSAGE not in caplog.text


async def test_mock_ignores_reasoning_effort_and_rejects_invalid_value(
    api_client: AsyncClient, proxy_env: dict[str, str]
) -> None:
    headers = {"X-Internal-Token": proxy_env["token"]}
    ok = await api_client.post(
        "/internal/chat",
        headers=headers,
        json={"messages": [{"role": "user", "content": "hi"}], "reasoning_effort": "xhigh"},
    )
    assert ok.status_code == 200
    assert ok.json()["reasoning_tokens"] == 0 and ok.json()["model"] == "mock"

    bad = await api_client.post(
        "/internal/chat",
        headers=headers,
        json={"messages": [{"role": "user", "content": "hi"}], "reasoning_effort": "minimal"},
    )
    assert bad.status_code == 400
    assert bad.json()["error"]["code"] == "VALIDATION_FAILED"


# --- upstream error classification ------------------------------------------------------------


@pytest.mark.parametrize(
    ("status", "error_body", "expected_reason"),
    [
        (401, gms_error_body(401, code="invalid_api_key"), "auth"),
        (403, openai_error_body(code="forbidden"), "auth"),
        (404, gms_error_body(404, code="model_not_found"), "model_not_found"),
        (404, openai_error_body(code="model_not_found"), "model_not_found"),
        (
            400,
            gms_error_body(400, param="max_tokens", code="unsupported_parameter"),
            "unsupported_parameter",
        ),
        (
            400,
            openai_error_body(param="temperature", code="unsupported_value"),
            "unsupported_parameter",
        ),
        (400, gms_error_body(400, code="context_length_exceeded"), "upstream_error"),
        (500, gms_error_body(500, wrapped=False), "upstream_error"),
    ],
)
async def test_upstream_errors_are_classified_without_leaking_upstream_text(
    api_client: AsyncClient,
    live_env: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    status: int,
    error_body: dict[str, Any],
    expected_reason: str,
) -> None:
    caplog.set_level(logging.DEBUG)
    headers = {"X-Internal-Token": live_env["token"]}
    for path, body in (
        ("/internal/chat", {"messages": [{"role": "user", "content": "hi"}]}),
        ("/internal/chat/stream", {"messages": [{"role": "user", "content": "hi"}]}),
    ):
        server = FakeOpenAIServer(chat_status=status, chat_error_body=error_body)
        monkeypatch.setattr(main_mod, "_client_factory", lambda _cfg, s=server: _live(s))
        resp = await api_client.post(path, headers=headers, json=body)
        assert resp.status_code == 503, path
        err = resp.json()["error"]
        assert err["code"] == "AI_UNAVAILABLE"
        assert err["details"] == {"reason": expected_reason}
        app_logs = "\n".join(
            f"{r.getMessage()} {r.__dict__}" for r in caplog.records if r.name.startswith("app")
        )
        for leaked in (UPSTREAM_SECRET_MESSAGE, "upstream-host", MODEL_NAME, "fake-gms"):
            assert leaked not in resp.text
            assert leaked not in app_logs


async def test_embedding_model_not_found_is_classified(
    api_client: AsyncClient, live_env: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    server = FakeOpenAIServer(
        embed_status=404,
        embed_error_body=gms_error_body(404, code="model_not_found"),
    )
    monkeypatch.setattr(main_mod, "_client_factory", lambda _cfg: _live(server))
    resp = await api_client.post(
        "/internal/embed",
        headers={"X-Internal-Token": live_env["token"]},
        json={"texts": ["hello"], "purpose": "content"},
    )
    assert resp.status_code == 503
    assert resp.json()["error"]["details"] == {"reason": "model_not_found"}
    assert UPSTREAM_SECRET_MESSAGE not in resp.text


# --- embeddings -------------------------------------------------------------------------------


async def test_text_embedding_3_large_always_sends_dimensions(
    api_client: AsyncClient, live_env: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    server = FakeOpenAIServer(embed_model="text-embedding-3-large")
    monkeypatch.setattr(main_mod, "_client_factory", lambda _cfg: _live(server))
    headers = {"X-Internal-Token": live_env["token"]}
    for purpose in ("content", "query", "content"):
        resp = await api_client.post(
            "/internal/embed",
            headers=headers,
            json={"texts": ["CPU 스케줄링"], "purpose": purpose},
        )
        assert resp.status_code == 200
        assert resp.json()["dim"] == 1536
        assert len(resp.json()["vectors"][0]) == 1536

    embed_bodies = [r.body for r in server.requests if r.path.endswith("/embeddings")]
    assert len(embed_bodies) == 3
    assert all(b is not None and b["dimensions"] == 1536 for b in embed_bodies)
    assert all(b is not None and b["model"] == "text-embedding-3-large" for b in embed_bodies)


# --- logs -------------------------------------------------------------------------------------


@pytest.mark.parametrize("level", ["DEBUG", "INFO"])
def test_configure_logging_quiets_third_party_http_loggers(level: str) -> None:
    from app.logging import QUIET_THIRD_PARTY_LOGGERS, configure_logging

    root = logging.getLogger()
    saved_root = root.level
    saved = {n: logging.getLogger(n).level for n in QUIET_THIRD_PARTY_LOGGERS}
    try:
        configure_logging(level)
        for name in QUIET_THIRD_PARTY_LOGGERS:
            # httpx logs request URLs at INFO, openai logs request bodies at DEBUG.
            assert logging.getLogger(name).getEffectiveLevel() >= logging.WARNING
    finally:
        root.setLevel(saved_root)
        for name, lvl in saved.items():
            logging.getLogger(name).setLevel(lvl)


async def test_ai_call_log_includes_reasoning_tokens(
    api_client: AsyncClient,
    live_env: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    server = FakeOpenAIServer(chat_reasoning_tokens=12)
    monkeypatch.setattr(
        main_mod, "_client_factory", lambda _cfg: _live(server, reasoning_effort="low")
    )
    caplog.set_level(logging.INFO, logger="app.main")
    resp = await api_client.post(
        "/internal/chat",
        headers={"X-Internal-Token": live_env["token"]},
        json={"messages": [{"role": "user", "content": "hi"}], "max_tokens": 64},
    )
    assert resp.status_code == 200
    records = [r for r in caplog.records if getattr(r, "route", None) == "/internal/chat"]
    assert records and records[-1].reasoning_tokens == 12  # type: ignore[attr-defined]


async def test_stream_reasoning_effort_rejection_keeps_stream_options(
    live_env: dict[str, str],
) -> None:
    server = FakeOpenAIServer(
        reject_reasoning_effort=True, reject_reasoning_effort_code="unsupported_value"
    )
    client = _live(server)
    try:
        chunks = [c async for c in client.stream_chat([{"role": "user", "content": "hi"}])]
    finally:
        await client.aclose()
    assert "".join(c.text for c in chunks) == "안녕하세요!"
    assert chunks[-1].done and chunks[-1].tokens_in == 11  # usage still requested
    bodies = _chat_bodies(server)
    assert [("reasoning_effort" in b, "stream_options" in b) for b in bodies] == [
        (True, True),
        (False, True),
    ]
