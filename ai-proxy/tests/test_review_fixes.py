"""PR #42 review fixes: disconnect cleanup (M1/L2), stream_options scope (M2), unhandled error
boundary (L1), settlement on failure (L3), deadlines (L5), reservation headroom (N1) and the
shared upstream client (N3)."""

from __future__ import annotations

import asyncio
import logging
import secrets
import time
from typing import Any

import httpx
import pytest
from httpx import AsyncClient

from app import main as main_mod
from app.budget import read_budget_used
from app.check import run_llm_check
from app.config import get_settings, reset_settings_cache
from app.errors import AIUnavailableError
from app.llm import (
    LiveLLMClient,
    build_llm_client,
    close_shared_clients,
    estimate_tokens,
    get_process_compat,
    shared_client_count,
)
from app.redis_store import get_async_redis
from tests.fake_openai import FakeOpenAIServer, gms_error_body
from tests.realsocket import serve_app_on_socket, wait_until

STREAM_ROUTE = "/internal/chat/stream"


async def _noop_sleep(_sec: float) -> None:
    return None


def _live(server: FakeOpenAIServer, **overrides: Any) -> LiveLLMClient:
    kwargs: dict[str, Any] = {
        "base_url": "https://fake-gms.internal/v1",
        "api_key": secrets.token_urlsafe(16),
        "model": "gms-chat-model",
        "embed_model": "text-embedding-3-large",
        "embed_dim": 1536,
        "max_retries": 2,
        "retry_base_delay_sec": 0.0,
        "sleep": _noop_sleep,
        "http_client": server.make_http_client(),
    }
    kwargs.update(overrides)
    return LiveLLMClient(**kwargs)


def _stream_logs(caplog: pytest.LogCaptureFixture, result: str) -> list[logging.LogRecord]:
    return [
        r
        for r in caplog.records
        if getattr(r, "route", None) == STREAM_ROUTE and getattr(r, "result", None) == result
    ]


@pytest.fixture
def live_env(proxy_env: dict[str, str], monkeypatch: pytest.MonkeyPatch) -> dict[str, str]:
    monkeypatch.setenv("LLM_MODE", "live")
    monkeypatch.setenv("LLM_BASE_URL", "https://fake-gms.internal/v1")
    monkeypatch.setenv("LLM_API_KEY", secrets.token_urlsafe(16))
    monkeypatch.setenv("LLM_MODEL", "gms-chat-model")
    monkeypatch.setenv("EMBED_MODEL", "text-embedding-3-large")
    monkeypatch.setenv("AI_DAILY_BUDGET_TOKENS", "100000")
    reset_settings_cache()
    return proxy_env


# --- M1: mid-stream disconnects over a real socket -------------------------------------------


async def _open_and_hang_up_after_first_token(base_url: str, token: str) -> None:
    async with (
        httpx.AsyncClient(base_url=base_url) as http,
        http.stream(
            "POST",
            STREAM_ROUTE,
            headers={"X-Internal-Token": token},
            json={"messages": [{"role": "user", "content": "hi"}], "max_tokens": 500},
        ) as resp,
    ):
        assert resp.status_code == 200
        async for line in resp.aiter_lines():
            if line.startswith("event: token"):
                break


@pytest.mark.parametrize("concurrent", [False, True])
async def test_mid_stream_disconnects_always_clean_up(
    live_env: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    concurrent: bool,
) -> None:
    runs = 5
    caplog.set_level(logging.INFO, logger="app.main")
    server = FakeOpenAIServer(
        stream_chunks=["첫번째토큰", "두번째토큰", "세번째토큰"],
        stream_after_first_delay_sec=0.5,
    )
    closed_clients: list[bool] = []

    def factory(_cfg: Any) -> LiveLLMClient:
        client = _live(server)
        original = client.aclose

        async def tracked_aclose() -> None:
            await original()
            closed_clients.append(True)

        client.aclose = tracked_aclose  # type: ignore[method-assign]
        return client

    monkeypatch.setattr(main_mod, "_client_factory", factory)
    cfg = get_settings()
    redis = get_async_redis(cfg)

    async with serve_app_on_socket() as base_url:
        if concurrent:
            await asyncio.gather(
                *(
                    _open_and_hang_up_after_first_token(base_url, live_env["token"])
                    for _ in range(runs)
                )
            )
        else:
            for _ in range(runs):
                await _open_and_hang_up_after_first_token(base_url, live_env["token"])
        assert await wait_until(lambda: len(_stream_logs(caplog, "disconnected")) == runs)

    assert len(server.opened_streams) == runs
    assert all(s.closed for s in server.opened_streams)
    assert len(closed_clients) == runs
    assert _stream_logs(caplog, "ok") == []
    # Each run: input estimate 1 ("hi") + first token 3 ("첫번째토큰").
    assert await read_budget_used(redis, cfg) == runs * (1 + 3)


# --- L2: disconnect before the first token ---------------------------------------------------


async def test_disconnect_before_first_token_cancels_upstream_immediately(
    live_env: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.INFO, logger="app.main")
    server = FakeOpenAIServer(stream_first_delay_sec=3.0)
    monkeypatch.setattr(main_mod, "_client_factory", lambda _cfg: _live(server))
    cfg = get_settings()
    redis = get_async_redis(cfg)

    async with serve_app_on_socket() as base_url, httpx.AsyncClient(base_url=base_url) as http:
        started = time.perf_counter()
        with pytest.raises(TimeoutError):
            await asyncio.wait_for(
                http.post(
                    STREAM_ROUTE,
                    headers={"X-Internal-Token": live_env["token"]},
                    json={"messages": [{"role": "user", "content": "hi"}], "max_tokens": 500},
                ),
                timeout=0.3,
            )
        assert await wait_until(
            lambda: bool(server.opened_streams) and server.opened_streams[0].closed, timeout=2.0
        )
        # Upstream was closed long before its first token (3 s) would have arrived.
        assert time.perf_counter() - started < 2.0
        assert await wait_until(lambda: len(_stream_logs(caplog, "disconnected")) == 1)

    # The prompt was already sent upstream: input estimate stays charged, reservation released.
    assert await read_budget_used(redis, cfg) == 1


# --- M2: stream_options fallback only for a stream_options rejection --------------------------


async def test_unrelated_400_does_not_disable_stream_options(
    api_client: AsyncClient,
    live_env: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    server = FakeOpenAIServer(
        chat_status=[400, 200],
        chat_error_body=gms_error_body(400, param="prompt", code="content_filter"),
    )
    monkeypatch.setattr(main_mod, "_client_factory", lambda _cfg: _live(server))
    headers = {"X-Internal-Token": live_env["token"]}
    body = {"messages": [{"role": "user", "content": "hi"}], "max_tokens": 200}

    bad = await api_client.post(STREAM_ROUTE, headers=headers, json=body)
    assert bad.status_code == 503
    assert bad.json()["error"]["details"] == {"reason": "upstream_error"}
    assert len(server.requests) == 1  # no fallback retry
    assert get_process_compat().stream_options_supported is True

    ok = await api_client.post(STREAM_ROUTE, headers=headers, json=body)
    assert ok.status_code == 200
    assert "stream_options" in (server.requests[-1].body or {})
    cfg = get_settings()
    # Settled with the upstream usage (11 + 7), not a len/2 estimate.
    assert await read_budget_used(get_async_redis(cfg), cfg) == 11 + 7


async def test_stream_options_rejection_falls_back_and_omits(
    live_env: dict[str, str],
) -> None:
    server = FakeOpenAIServer(stream_reject_options=True)
    client = _live(server)
    try:
        chunks = [c async for c in client.stream_chat([{"role": "user", "content": "hi"}])]
    finally:
        await client.aclose()
    assert "".join(c.text for c in chunks) == "안녕하세요!"
    assert [("stream_options" in (r.body or {})) for r in server.requests] == [True, False]
    assert get_process_compat().stream_options_supported is False


# --- L1: unhandled exceptions never reach uvicorn ---------------------------------------------


async def test_unhandled_exception_returns_envelope_without_leaking(
    live_env: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    marker = f"SECRET-MARKER-{secrets.token_hex(4)}"

    async def boom(*_args: Any, **_kwargs: Any) -> Any:
        raise ValueError(marker)

    monkeypatch.setattr(main_mod, "run_llm_check", boom)
    caplog.set_level(logging.DEBUG)
    req_id = f"tr_{secrets.token_hex(8)}"

    async with serve_app_on_socket() as base_url, httpx.AsyncClient(base_url=base_url) as http:
        resp = await http.get(
            "/internal/llm-check",
            headers={"X-Internal-Token": live_env["token"], "X-Request-ID": req_id},
        )
        await asyncio.sleep(0.05)

    assert resp.status_code == 500
    assert resp.headers["X-Request-ID"] == req_id
    err = resp.json()["error"]
    assert err["code"] == "INTERNAL_ERROR" and err["trace_id"] == req_id
    assert marker not in resp.text
    assert marker not in caplog.text
    assert "Exception in ASGI application" not in caplog.text
    boundary_logs = [r for r in caplog.records if "Unhandled ai-proxy exception" in r.getMessage()]
    assert len(boundary_logs) == 1
    assert boundary_logs[0].trace_id == req_id  # type: ignore[attr-defined]
    assert boundary_logs[0].exc_info is None


async def test_request_id_header_is_set_on_success_and_generated_when_missing(
    api_client: AsyncClient,
) -> None:
    resp = await api_client.get("/health", headers={"X-Request-ID": "tr_custom_1"})
    assert resp.headers["X-Request-ID"] == "tr_custom_1"
    generated = (await api_client.get("/health")).headers["X-Request-ID"]
    assert generated.startswith("tr_")


# --- L3: settlement on failures, no non-idempotent retries -----------------------------------


async def test_non_stream_read_timeout_is_not_retried_and_keeps_input_estimate(
    api_client: AsyncClient,
    live_env: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    server = FakeOpenAIServer(chat_status="timeout")
    monkeypatch.setattr(main_mod, "_client_factory", lambda _cfg: _live(server))
    messages = [{"role": "user", "content": "지도교수 요약 요청입니다"}]
    resp = await api_client.post(
        "/internal/chat",
        headers={"X-Internal-Token": live_env["token"]},
        json={"messages": messages, "max_tokens": 300},
    )
    assert resp.status_code == 503
    assert resp.json()["error"]["details"] == {"reason": "timeout"}
    assert len(server.requests) == 1  # read timeout: upstream may be generating -> no retry
    cfg = get_settings()
    assert await read_budget_used(get_async_redis(cfg), cfg) == estimate_tokens(
        messages[0]["content"]
    )


async def test_non_stream_connect_error_is_retried_and_refunded(
    api_client: AsyncClient,
    live_env: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    server = FakeOpenAIServer(chat_status="connect_error")
    monkeypatch.setattr(main_mod, "_client_factory", lambda _cfg: _live(server))
    resp = await api_client.post(
        "/internal/chat",
        headers={"X-Internal-Token": live_env["token"]},
        json={"messages": [{"role": "user", "content": "hi"}], "max_tokens": 300},
    )
    assert resp.status_code == 503
    assert resp.json()["error"]["details"] == {"reason": "upstream_error"}
    assert len(server.requests) == 3
    cfg = get_settings()
    assert await read_budget_used(get_async_redis(cfg), cfg) == 0


# --- L5: overall deadlines -------------------------------------------------------------------


async def test_non_stream_total_timeout_bounds_retries(live_env: dict[str, str]) -> None:
    server = FakeOpenAIServer(chat_status=500)
    client = _live(
        server, retry_base_delay_sec=0.25, sleep=asyncio.sleep, call_total_timeout_sec=0.3
    )
    started = time.perf_counter()
    try:
        with pytest.raises(AIUnavailableError) as exc_info:
            await client.chat([{"role": "user", "content": "hi"}], max_tokens=10)
    finally:
        await client.aclose()
    assert exc_info.value.details == {"reason": "timeout"}
    assert time.perf_counter() - started < 1.0


async def test_stream_first_token_deadline(live_env: dict[str, str]) -> None:
    server = FakeOpenAIServer(stream_first_delay_sec=2.0)
    client = _live(server, first_token_deadline_sec=0.3)
    started = time.perf_counter()
    try:
        with pytest.raises(AIUnavailableError) as exc_info:
            async for _ in client.stream_chat([{"role": "user", "content": "hi"}]):
                pass
    finally:
        await client.aclose()
    assert exc_info.value.details == {"reason": "timeout"}
    assert time.perf_counter() - started < 1.5
    assert server.opened_streams[0].closed is True


async def test_llm_check_total_deadline(live_env: dict[str, str]) -> None:
    server = FakeOpenAIServer(stream_first_delay_sec=5.0)
    client = _live(server)
    started = time.perf_counter()
    try:
        result = await run_llm_check(get_settings(), client=client, total_timeout_sec=0.5)
    finally:
        await client.aclose()
    assert time.perf_counter() - started < 2.0
    streaming = next(c for c in result.checks if c.name == "streaming")
    assert streaming.ok is False
    assert result.ok is False


# --- N1: reservation covers a reasoning_effort fallback --------------------------------------


async def test_reservation_includes_headroom_until_reasoning_effort_confirmed(
    api_client: AsyncClient,
    live_env: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    server = FakeOpenAIServer()
    monkeypatch.setattr(main_mod, "_client_factory", lambda _cfg: _live(server))
    reserved: list[int] = []
    real_reserve = main_mod.reserve_budget

    async def spy(redis: Any, cfg: Any, amount: int) -> Any:
        reserved.append(amount)
        return await real_reserve(redis, cfg, amount)

    monkeypatch.setattr(main_mod, "reserve_budget", spy)
    body = {"messages": [{"role": "user", "content": "hi"}], "max_tokens": 100}
    headers = {"X-Internal-Token": live_env["token"]}
    for _ in range(2):
        assert (
            await api_client.post("/internal/chat", headers=headers, json=body)
        ).status_code == 200

    # 1st: effort "none" not yet confirmed -> headroom reserved; 2nd: confirmed -> none.
    assert reserved == [1 + 100 + 1024, 1 + 100]
    assert [r.body["max_completion_tokens"] for r in server.requests] == [100, 100]  # type: ignore[index]


# --- N3: one shared upstream client per process ----------------------------------------------


async def test_build_llm_client_shares_one_upstream_client(live_env: dict[str, str]) -> None:
    first = build_llm_client(get_settings())
    second = build_llm_client(get_settings())
    assert isinstance(first, LiveLLMClient) and isinstance(second, LiveLLMClient)
    assert first._client is second._client  # noqa: SLF001
    assert shared_client_count() == 1

    await first.aclose()  # borrowed: must stay open for the next request
    assert first._client.is_closed() is False  # noqa: SLF001

    await close_shared_clients()
    assert second._client.is_closed() is True  # noqa: SLF001
    assert shared_client_count() == 0
