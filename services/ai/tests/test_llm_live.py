"""Unit tests for LiveLLMClient using FakeOpenAIServer (httpx.MockTransport)."""

from __future__ import annotations

import pytest
from pydantic import SecretStr
from tests.fake_openai import FakeOpenAIServer

from app.llm.client import (
    DEFAULT_EMBED_DIM,
    LiveLLMClient,
    LLMEmbeddingDimensionError,
    LLMUnavailableError,
    estimate_tokens,
)

FAKE_API_KEY = "test-SENTINEL-not-a-real-key-7f3a9c"


def _make_live_client(server: FakeOpenAIServer) -> LiveLLMClient:
    return LiveLLMClient(
        base_url="https://gms.example.invalid/v1",
        api_key=SecretStr(FAKE_API_KEY),
        model="gpt-4o-mini",
        embed_model="text-embedding-3-small",
        embed_dim=DEFAULT_EMBED_DIM,
        http_client=server.make_http_client(),
    )


async def test_live_chat_with_and_without_usage() -> None:
    server = FakeOpenAIServer(chat_text="CPU 스케줄링 응답", chat_include_usage=True)
    client = _make_live_client(server)
    try:
        res = await client.chat(
            [{"role": "user", "content": "RR 설명해 줘"}],
            max_tokens=64,
            temperature=0.2,
        )
        assert res.text == "CPU 스케줄링 응답"
        assert res.tokens_in == 12
        assert res.tokens_out == 5
        assert res.model == "gpt-4o-mini"
        assert server.requests[-1].body is not None
        assert server.requests[-1].body["max_completion_tokens"] == 64
        assert "max_tokens" not in server.requests[-1].body
        assert server.requests[-1].body["temperature"] == 0.2
    finally:
        await client.aclose()

    server_no_usage = FakeOpenAIServer(chat_text="토큰 추정 확인", chat_include_usage=False)
    client2 = _make_live_client(server_no_usage)
    try:
        msg = "질문 텍스트"
        res2 = await client2.chat([{"role": "user", "content": msg}])
        assert res2.text == "토큰 추정 확인"
        assert res2.tokens_in == estimate_tokens(msg)
        assert res2.tokens_out == estimate_tokens("토큰 추정 확인")
    finally:
        await client2.aclose()


async def test_live_stream_chat_with_usage_and_estimation() -> None:
    server = FakeOpenAIServer(
        stream_chunks=["안녕", "하세요", "!"],
        stream_include_usage=True,
    )
    client = _make_live_client(server)
    try:
        chunks = [c async for c in client.stream_chat([{"role": "user", "content": "인사해 줘"}])]
        assert [c.text for c in chunks[:-1]] == ["안녕", "하세요", "!"]
        assert chunks[-1].done is True
        assert chunks[-1].tokens_in == 11
        assert chunks[-1].tokens_out == 7
        assert chunks[-1].model == "gpt-4o-mini"
        assert server.requests[-1].body is not None
        assert server.requests[-1].body["stream_options"] == {"include_usage": True}
    finally:
        await client.aclose()

    server_no_usage = FakeOpenAIServer(
        stream_chunks=["토큰", "추정"],
        stream_include_usage=False,
    )
    client2 = _make_live_client(server_no_usage)
    try:
        chunks2 = [c async for c in client2.stream_chat([{"role": "user", "content": "질문"}])]
        assert "".join(c.text for c in chunks2[:-1]) == "토큰추정"
        assert chunks2[-1].done is True
        assert chunks2[-1].tokens_in == estimate_tokens("질문")
        assert chunks2[-1].tokens_out == estimate_tokens("토큰추정")
    finally:
        await client2.aclose()


async def test_live_stream_rejects_stream_options_retries_once_and_remembers() -> None:
    server = FakeOpenAIServer(
        stream_chunks=["재시도", "성공"],
        stream_reject_options=True,
    )
    client = _make_live_client(server)
    try:
        first = [c async for c in client.stream_chat([{"role": "user", "content": "첫 호출"}])]
        assert "".join(c.text for c in first[:-1]) == "재시도성공"
        assert first[-1].done is True
        assert len(server.requests) == 2
        assert "stream_options" in (server.requests[0].body or {})
        assert "stream_options" not in (server.requests[1].body or {})

        # Second call remembers that stream_options is unsupported (no 400 retry needed).
        second = [c async for c in client.stream_chat([{"role": "user", "content": "두 번째"}])]
        assert "".join(c.text for c in second[:-1]) == "재시도성공"
        assert len(server.requests) == 3
        assert "stream_options" not in (server.requests[2].body or {})
    finally:
        await client.aclose()


async def test_live_embed_supports_dimensions() -> None:
    server = FakeOpenAIServer(embed_mode="support_dimensions")
    client = _make_live_client(server)
    try:
        res = await client.embed(["doc 1", "doc 2"])
        assert len(res.vectors) == 2
        assert all(len(v) == DEFAULT_EMBED_DIM for v in res.vectors)
        assert len(server.requests) == 1
        assert server.requests[0].body is not None
        assert server.requests[0].body["dimensions"] == DEFAULT_EMBED_DIM
    finally:
        await client.aclose()


async def test_live_embed_rejects_dimensions_retries_and_remembers() -> None:
    server = FakeOpenAIServer(embed_mode="reject_dimensions_return_1536")
    client = _make_live_client(server)
    try:
        res1 = await client.embed(["first"])
        assert len(res1.vectors[0]) == DEFAULT_EMBED_DIM
        assert len(server.requests) == 2
        assert (server.requests[0].body or {}).get("dimensions") == DEFAULT_EMBED_DIM
        assert "dimensions" not in (server.requests[1].body or {})

        # Second embed call omits dimensions directly.
        res2 = await client.embed(["second"])
        assert len(res2.vectors[0]) == DEFAULT_EMBED_DIM
        assert len(server.requests) == 3
        assert "dimensions" not in (server.requests[2].body or {})
    finally:
        await client.aclose()


async def test_live_embed_dimension_mismatch_raises_guidance() -> None:
    server = FakeOpenAIServer(embed_mode="reject_dimensions_return_3072")
    client = _make_live_client(server)
    try:
        with pytest.raises(LLMEmbeddingDimensionError) as exc_info:
            await client.embed(["too wide"])

        err = exc_info.value
        assert isinstance(err, LLMUnavailableError)
        assert err.status == 503
        assert err.code.value == "AI_UNAVAILABLE"
        assert err.actual_dimensions == 3072
        assert err.expected_dimensions == DEFAULT_EMBED_DIM
        assert "3072" in err.message
        assert "halfvec" in err.message
    finally:
        await client.aclose()


async def test_live_ping_models_and_404_405_fallback_only() -> None:
    # 200 on /models -> uses models.list()
    server_ok = FakeOpenAIServer(models_status=200)
    client_ok = _make_live_client(server_ok)
    try:
        latency = await client_ok.ping()
        assert latency >= 0
        assert client_ok.last_ping_method == "models"
        assert [r.path for r in server_ok.requests] == ["/v1/models"]
    finally:
        await client_ok.aclose()

    # 404 or 405 on /models -> falls back to minimal chat (max_tokens=1)
    for status in (404, 405):
        server_fb = FakeOpenAIServer(models_status=status, chat_status=200)
        client_fb = _make_live_client(server_fb)
        try:
            latency = await client_fb.ping()
            assert latency >= 0
            assert client_fb.last_ping_method == "chat"
            assert [r.path for r in server_fb.requests] == [
                "/v1/models",
                "/v1/chat/completions",
            ]
            fallback_body = server_fb.requests[1].body or {}
            assert "max_tokens" not in fallback_body
            assert "max_completion_tokens" not in fallback_body
            assert "temperature" not in fallback_body
        finally:
            await client_fb.aclose()

    # 401, 403, 500 on /models -> MUST NOT fall back to chat
    for status in (401, 403, 500):
        server_fail = FakeOpenAIServer(models_status=status, chat_status=200)
        client_fail = _make_live_client(server_fail)
        try:
            with pytest.raises(LLMUnavailableError) as exc_info:
                await client_fail.ping()
            assert exc_info.value.status == 503
            assert all(r.path == "/v1/models" for r in server_fail.requests)
        finally:
            await client_fail.aclose()


async def test_live_connection_and_timeout_errors_raise_unavailable() -> None:
    for failure in ("connect_error", "timeout", 500):
        server = FakeOpenAIServer(chat_status=failure)
        client = _make_live_client(server)
        try:
            with pytest.raises(LLMUnavailableError) as exc_info:
                await client.chat([{"role": "user", "content": "hi"}])
            assert exc_info.value.status == 503
            assert exc_info.value.code.value == "AI_UNAVAILABLE"
        finally:
            await client.aclose()


async def test_live_chat_and_stream_send_max_completion_tokens() -> None:
    server = FakeOpenAIServer(reject_max_tokens=True)
    client = _make_live_client(server)
    try:
        res = await client.chat([{"role": "user", "content": "hi"}], max_tokens=5)
        assert res.text == "pong"
        chat_body = server.requests[0].body or {}
        assert chat_body["max_completion_tokens"] == 5
        assert "max_tokens" not in chat_body

        chunks = [
            c async for c in client.stream_chat([{"role": "user", "content": "hi"}], max_tokens=5)
        ]
        assert chunks[-1].done is True
        stream_body = server.requests[1].body or {}
        assert stream_body["max_completion_tokens"] == 5
        assert "max_tokens" not in stream_body
    finally:
        await client.aclose()


async def test_live_embed_unrelated_400_does_not_disable_dimensions() -> None:
    # Server supports dimensions=1536, defaults to 3072 if omitted, and rejects "TOO LONG" with 400.
    server = FakeOpenAIServer(
        embed_mode="support_dimensions",
        embed_default_dim_without_param=3072,
        bad_input_sentinel="TOO LONG",
    )
    client = _make_live_client(server)
    try:
        with pytest.raises(LLMUnavailableError):
            await client.embed(["TOO LONG"])

        # Subsequent normal call MUST still send dimensions=1536 and succeed.
        res = await client.embed(["normal text"])
        assert len(res.vectors[0]) == DEFAULT_EMBED_DIM
        sent_dims = ["dimensions" in (req.body or {}) for req in server.requests]
        assert sent_dims == [True, False, True]
    finally:
        await client.aclose()


async def test_live_stream_unrelated_400_does_not_disable_stream_options() -> None:
    server = FakeOpenAIServer(
        stream_chunks=["정상", "응답"],
        stream_include_usage=True,
        bad_input_sentinel="TOO LONG",
    )
    client = _make_live_client(server)
    try:
        with pytest.raises(LLMUnavailableError):
            _ = [c async for c in client.stream_chat([{"role": "user", "content": "TOO LONG"}])]

        # Subsequent normal call MUST still send stream_options={"include_usage": True}.
        chunks = [c async for c in client.stream_chat([{"role": "user", "content": "normal"}])]
        assert "".join(c.text for c in chunks[:-1]) == "정상응답"
        assert chunks[-1].done is True
        assert chunks[-1].tokens_in == 11
        assert chunks[-1].tokens_out == 7
        sent_opts = ["stream_options" in (req.body or {}) for req in server.requests]
        assert sent_opts == [True, False, True]
    finally:
        await client.aclose()


async def test_live_422_fallback_for_embed_dimensions_and_stream_options() -> None:
    import json

    import httpx

    embed_calls: list[dict[str, object]] = []
    stream_calls: list[dict[str, object]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content.decode("utf-8")) if request.content else {}
        if request.url.path.endswith("/embeddings"):
            embed_calls.append(body)
            if "dimensions" in body:
                return httpx.Response(422, json={"error": {"message": "extra_forbidden"}})
            return httpx.Response(
                200,
                json={
                    "object": "list",
                    "model": "text-embedding-3-small",
                    "data": [{"object": "embedding", "index": 0, "embedding": [0.01] * 1536}],
                    "usage": {"prompt_tokens": 4, "total_tokens": 4},
                },
            )
        stream_calls.append(body)
        if "stream_options" in body:
            return httpx.Response(422, json={"error": {"message": "extra_forbidden"}})
        sse = (
            'data: {"id":"c1","object":"chat.completion.chunk","created":1,'
            '"model":"gpt-4o-mini","choices":[{"index":0,"delta":{"content":"OK"},'
            '"finish_reason":null}]}\n\n'
            "data: [DONE]\n\n"
        )
        return httpx.Response(
            200,
            headers={"content-type": "text/event-stream; charset=utf-8"},
            content=sse.encode("utf-8"),
        )

    client = LiveLLMClient(
        base_url="https://gms.example.invalid/v1",
        api_key=SecretStr(FAKE_API_KEY),
        model="gpt-4o-mini",
        embed_model="text-embedding-3-small",
        embed_dim=DEFAULT_EMBED_DIM,
        http_client=httpx.AsyncClient(transport=httpx.MockTransport(handler)),
    )
    try:
        emb = await client.embed(["hi"])
        assert len(emb.vectors[0]) == DEFAULT_EMBED_DIM
        assert ["dimensions" in c for c in embed_calls] == [True, False]

        chunks = [c async for c in client.stream_chat([{"role": "user", "content": "hi"}])]
        assert "".join(c.text for c in chunks[:-1]) == "OK"
        assert ["stream_options" in c for c in stream_calls] == [True, False]
    finally:
        await client.aclose()


async def test_live_stream_chat_closes_underlying_stream_on_early_exit() -> None:
    closed = False

    class FakeStream:
        def __aiter__(self) -> FakeStream:
            return self

        async def __anext__(self) -> object:
            return type(
                "Chunk",
                (),
                {
                    "model": "gpt-4o-mini",
                    "choices": [
                        type("Choice", (), {"delta": type("Delta", (), {"content": "tok"})()})()
                    ],
                    "usage": None,
                },
            )()

        async def close(self) -> None:
            nonlocal closed
            closed = True

    client = LiveLLMClient(
        base_url="https://gms.example.invalid/v1",
        api_key=SecretStr(FAKE_API_KEY),
        model="gpt-4o-mini",
        embed_model="text-embedding-3-small",
    )

    async def fake_create(**_kwargs: object) -> FakeStream:
        return FakeStream()

    client._client.chat.completions.create = fake_create  # type: ignore[method-assign]
    try:
        agen = client.stream_chat([{"role": "user", "content": "hi"}])
        first = await agen.__anext__()
        assert first.text == "tok"
        await agen.aclose()
        assert closed is True
    finally:
        await client.aclose()
