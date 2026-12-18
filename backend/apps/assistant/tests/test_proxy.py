from __future__ import annotations

import json
import secrets
from collections.abc import AsyncIterator

import httpx
import pytest
from django.test import override_settings

from apps.assistant import proxy
from apps.common.exceptions import ApiError, ErrorCode, ServiceUnavailable, ValidationFailed
from apps.common.logging import REQUEST_ID_HEADER, trace_id_var


def _err_response(
    status: int,
    code: str,
    message: str,
    details: dict | None = None,
) -> httpx.Response:
    return httpx.Response(
        status,
        json={
            "error": {
                "code": code,
                "message": message,
                "details": details or {},
                "trace_id": "tr_proxy",
            }
        },
    )


class _TrackedAsyncStream(httpx.AsyncByteStream):
    def __init__(self, chunks: list[bytes]) -> None:
        self._chunks = chunks
        self.closed = False

    async def __aiter__(self) -> AsyncIterator[bytes]:
        for chunk in self._chunks:
            yield chunk

    async def aclose(self) -> None:
        self.closed = True


def test_sync_proxy_methods_forward_token_and_trace_id() -> None:
    token = secrets.token_urlsafe(24)
    seen_headers: list[dict[str, str]] = []
    seen_bodies: list[dict] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen_headers.append(dict(request.headers))
        if request.content:
            seen_bodies.append(json.loads(request.content.decode("utf-8")))
        if request.method == "GET" and request.url.path == "/internal/embed":
            return httpx.Response(200, json={"model": "mock", "dim": 1536, "ai_mode": "mock"})
        if request.method == "POST" and request.url.path == "/internal/embed":
            return httpx.Response(
                200,
                json={"vectors": [[0.1, 0.2]], "model": "mock", "dim": 2, "tokens": 3},
            )
        if request.method == "POST" and request.url.path == "/internal/chat":
            return httpx.Response(
                200,
                json={
                    "content": "ok",
                    "tool_calls": [],
                    "tokens_in": 4,
                    "tokens_out": 2,
                    "model": "mock",
                    "latency_ms": 5,
                },
            )
        if request.method == "GET" and request.url.path == "/internal/llm-check":
            return httpx.Response(
                200,
                json={
                    "ok": True,
                    "ai_mode": "mock",
                    "checked_at": "2026-12-12T00:00:00Z",
                    "checks": [],
                },
            )
        raise AssertionError(f"Unexpected request: {request.method} {request.url}")

    transport = httpx.MockTransport(handler)
    reset_token = trace_id_var.set("tr_forward123")
    try:
        with override_settings(
            AI_PROXY_URL="http://ai-proxy.local",
            INTERNAL_API_TOKEN=token,
        ):
            model_info = proxy.get_embed_model(transport=transport)
            emb = proxy.embed(["hello"], purpose="query", transport=transport)
            chat_res = proxy.chat(
                [{"role": "user", "content": "hi"}],
                max_tokens=64,
                temperature=0.2,
                tools=[{"type": "function", "function": {"name": "lookup"}}],
                tool_choice="auto",
                response_format={"type": "json_object"},
                transport=transport,
            )
            chk = proxy.llm_check(transport=transport)
    finally:
        trace_id_var.reset(reset_token)

    assert model_info["model"] == "mock"
    assert emb["tokens"] == 3
    assert chat_res["content"] == "ok"
    assert chk["ok"] is True

    assert len(seen_headers) == 4
    for headers in seen_headers:
        assert headers[proxy.INTERNAL_TOKEN_HEADER.lower()] == token
        assert headers[REQUEST_ID_HEADER.lower()] == "tr_forward123"

    assert seen_bodies[0] == {"texts": ["hello"], "purpose": "query"}
    assert seen_bodies[1]["tools"][0]["function"]["name"] == "lookup"
    assert seen_bodies[1]["tool_choice"] == "auto"
    assert seen_bodies[1]["response_format"] == {"type": "json_object"}


def test_error_mapping_429_budget_exceeded() -> None:
    transport = httpx.MockTransport(
        lambda req: _err_response(
            429,
            "AI_BUDGET_EXCEEDED",
            "예산 초과",
            {"limit": 1000},
        )
    )
    with pytest.raises(ApiError) as exc_info:
        proxy.chat([{"role": "user", "content": "hi"}], transport=transport)

    assert exc_info.value.status_code == 429
    assert exc_info.value.code == ErrorCode.AI_BUDGET_EXCEEDED
    assert exc_info.value.details == {"limit": 1000}


def test_error_mapping_400_validation_failed() -> None:
    transport = httpx.MockTransport(
        lambda req: _err_response(
            400,
            "VALIDATION_FAILED",
            "입력 상한 초과",
            {"texts": ["최대 64개"]},
        )
    )
    with pytest.raises(ValidationFailed) as exc_info:
        proxy.embed(["a"], transport=transport)

    assert exc_info.value.status_code == 400
    assert exc_info.value.code == ErrorCode.VALIDATION_FAILED


def test_error_mapping_503_preserves_reason_and_dimensions() -> None:
    transport = httpx.MockTransport(
        lambda req: _err_response(
            503,
            "AI_UNAVAILABLE",
            "임베딩 차원 불일치",
            {
                "reason": "dimension_mismatch",
                "expected_dimensions": 1536,
                "actual_dimensions": 768,
                "extra_ignored": "secret-like",
            },
        )
    )
    with pytest.raises(ServiceUnavailable) as exc_info:
        proxy.embed(["a"], transport=transport)

    assert exc_info.value.status_code == 503
    assert exc_info.value.code == ErrorCode.AI_UNAVAILABLE
    assert exc_info.value.details == {
        "reason": "dimension_mismatch",
        "expected_dimensions": 1536,
        "actual_dimensions": 768,
    }


def test_error_mapping_403_and_500_become_ai_unavailable() -> None:
    for status in (403, 500):
        transport = httpx.MockTransport(
            lambda req, s=status: _err_response(s, "FORBIDDEN", "denied")
        )
        with pytest.raises(ServiceUnavailable) as exc_info:
            proxy.llm_check(transport=transport)
        assert exc_info.value.code == ErrorCode.AI_UNAVAILABLE


def test_error_mapping_connect_and_timeout_errors() -> None:
    def raise_connect(req: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused", request=req)

    def raise_timeout(req: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("timed out", request=req)

    with pytest.raises(ServiceUnavailable) as connect_exc:
        proxy.llm_check(transport=httpx.MockTransport(raise_connect))
    assert connect_exc.value.code == ErrorCode.AI_UNAVAILABLE
    assert connect_exc.value.details == {"reason": "upstream_error"}

    with pytest.raises(ServiceUnavailable) as timeout_exc:
        proxy.llm_check(transport=httpx.MockTransport(raise_timeout))
    assert timeout_exc.value.code == ErrorCode.AI_UNAVAILABLE
    assert timeout_exc.value.details == {"reason": "timeout"}


@pytest.mark.asyncio
async def test_stream_chat_parses_sse_events_and_forwards_trace_id() -> None:
    seen: dict[str, str] = {}
    done_json = json.dumps(
        {
            "tokens_in": 5,
            "tokens_out": 4,
            "model": "mock",
            "first_token_ms": 10,
            "latency_ms": 20,
        }
    )
    sse_payload = (
        'event: meta\ndata: {"model":"mock","ai_mode":"mock"}\n\n'
        'event: token\ndata: {"text":"안녕"}\n\n'
        'event: token\ndata: {"text":"하세요"}\n\n'
        f"event: done\ndata: {done_json}\n\n"
    ).encode()

    async def handler(request: httpx.Request) -> httpx.Response:
        seen.update(dict(request.headers))
        return httpx.Response(
            200,
            headers={"content-type": "text/event-stream"},
            stream=_TrackedAsyncStream([sse_payload]),
        )

    reset_token = trace_id_var.set("tr_stream99")
    try:
        events = [
            ev
            async for ev in proxy.stream_chat(
                [{"role": "user", "content": "hi"}],
                mock_reply="안녕하세요",
                transport=httpx.MockTransport(handler),
            )
        ]
    finally:
        trace_id_var.reset(reset_token)

    assert seen[REQUEST_ID_HEADER.lower()] == "tr_stream99"
    assert [e.event for e in events] == ["meta", "token", "token", "done"]
    assert "".join(e.data["text"] for e in events if e.event == "token") == "안녕하세요"
    assert events[-1].data["tokens_out"] == 4


@pytest.mark.asyncio
async def test_stream_chat_closes_upstream_when_caller_breaks_early() -> None:
    done_line = (
        b'event: done\ndata: {"tokens_in":1,"tokens_out":2,'
        b'"model":"mock","first_token_ms":1,"latency_ms":2}\n\n'
    )
    tracked = _TrackedAsyncStream(
        [
            b'event: meta\ndata: {"model":"mock","ai_mode":"mock"}\n\n',
            b'event: token\ndata: {"text":"first"}\n\n',
            b'event: token\ndata: {"text":"second"}\n\n',
            done_line,
        ]
    )

    async def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            headers={"content-type": "text/event-stream"},
            stream=tracked,
        )

    stream = proxy.stream_chat(
        [{"role": "user", "content": "hi"}],
        transport=httpx.MockTransport(handler),
    )
    received: list[proxy.ProxyStreamEvent] = []
    async for ev in stream:
        received.append(ev)
        if ev.event == "token":
            break
    await stream.aclose()

    assert [e.event for e in received] == ["meta", "token"]
    assert tracked.closed is True


@pytest.mark.asyncio
async def test_stream_chat_maps_prestream_429_and_transport_error() -> None:
    async def budget_handler(request: httpx.Request) -> httpx.Response:
        return _err_response(429, "AI_BUDGET_EXCEEDED", "예산 초과")

    with pytest.raises(ApiError) as exc_info:
        async for _ in proxy.stream_chat(
            [{"role": "user", "content": "hi"}],
            transport=httpx.MockTransport(budget_handler),
        ):
            pass
    assert exc_info.value.status_code == 429
    assert exc_info.value.code == ErrorCode.AI_BUDGET_EXCEEDED

    async def err_handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("down", request=request)

    with pytest.raises(ServiceUnavailable) as conn_exc:
        async for _ in proxy.stream_chat(
            [{"role": "user", "content": "hi"}],
            transport=httpx.MockTransport(err_handler),
        ):
            pass
    assert conn_exc.value.code == ErrorCode.AI_UNAVAILABLE
    assert conn_exc.value.details == {"reason": "upstream_error"}


def test_chat_forwards_optional_reasoning_effort() -> None:
    sent: list[dict] = []

    def handler(request: httpx.Request) -> httpx.Response:
        sent.append(json.loads(request.content.decode("utf-8")))
        return httpx.Response(
            200,
            json={
                "content": "ok",
                "tool_calls": [],
                "tokens_in": 3,
                "tokens_out": 9,
                "model": "mock",
                "latency_ms": 1,
                "reasoning_tokens": 6,
            },
        )

    transport = httpx.MockTransport(handler)
    messages = [{"role": "user", "content": "hi"}]
    with override_settings(INTERNAL_API_TOKEN=secrets.token_urlsafe(16)):
        default_res = proxy.chat(messages, transport=transport)
        low_res = proxy.chat(messages, reasoning_effort="low", transport=transport)

    assert "reasoning_effort" not in sent[0]
    assert sent[1]["reasoning_effort"] == "low"
    assert default_res["reasoning_tokens"] == 6 and low_res["reasoning_tokens"] == 6


@pytest.mark.parametrize(
    "reason", ["auth", "model_not_found", "unsupported_parameter", "timeout", "upstream_error"]
)
def test_error_mapping_503_preserves_upstream_reason_codes(reason: str) -> None:
    transport = httpx.MockTransport(
        lambda req: _err_response(503, "AI_UNAVAILABLE", "AI 오류", {"reason": reason})
    )
    with pytest.raises(ServiceUnavailable) as exc_info:
        proxy.chat([{"role": "user", "content": "hi"}], transport=transport)
    assert exc_info.value.code == ErrorCode.AI_UNAVAILABLE
    assert exc_info.value.details == {"reason": reason}


@pytest.mark.parametrize(
    ("status", "code", "proxy_message"),
    [
        (403, "FORBIDDEN", "접근 권한이 없어요."),
        (500, "INTERNAL_ERROR", "서버 내부 오류가 발생했어요."),
        (502, "AI_UNAVAILABLE", "프록시 메시지"),
    ],
)
def test_non_user_facing_proxy_errors_use_default_message(
    status: int, code: str, proxy_message: str, caplog: pytest.LogCaptureFixture
) -> None:
    transport = httpx.MockTransport(lambda req: _err_response(status, code, proxy_message))
    with caplog.at_level("WARNING", logger="apps.assistant.proxy"):
        with pytest.raises(ServiceUnavailable) as exc_info:
            proxy.chat([{"role": "user", "content": "hi"}], transport=transport)
    assert exc_info.value.code == ErrorCode.AI_UNAVAILABLE
    assert exc_info.value.message == proxy.DEFAULT_UNAVAILABLE_MESSAGE
    assert proxy_message not in caplog.text
    assert f"code={code}" in caplog.text


def test_user_facing_proxy_messages_pass_through() -> None:
    unavailable = httpx.MockTransport(
        lambda req: _err_response(
            503, "AI_UNAVAILABLE", "AI 응답 시간이 초과되었어요.", {"reason": "timeout"}
        )
    )
    with pytest.raises(ServiceUnavailable) as exc_info:
        proxy.chat([{"role": "user", "content": "hi"}], transport=unavailable)
    assert exc_info.value.message == "AI 응답 시간이 초과되었어요."

    budget = httpx.MockTransport(
        lambda req: _err_response(429, "AI_BUDGET_EXCEEDED", "오늘 전체 AI 예산에 도달했어요!")
    )
    with pytest.raises(ApiError) as budget_exc:
        proxy.chat([{"role": "user", "content": "hi"}], transport=budget)
    assert budget_exc.value.message == "오늘 전체 AI 예산에 도달했어요!"

    invalid = httpx.MockTransport(
        lambda req: _err_response(400, "VALIDATION_FAILED", "messages.0.role: 내부 메시지")
    )
    with pytest.raises(ValidationFailed) as invalid_exc:
        proxy.chat([{"role": "user", "content": "hi"}], transport=invalid)
    assert invalid_exc.value.message == proxy.DEFAULT_VALIDATION_MESSAGE


def test_httpx_request_logs_are_quiet_in_django() -> None:
    import logging

    from apps.assistant.apps import QUIET_HTTP_LOGGERS

    for name in QUIET_HTTP_LOGGERS:
        assert logging.getLogger(name).getEffectiveLevel() >= logging.WARNING
