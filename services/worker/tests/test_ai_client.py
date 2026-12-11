"""Worker → AI Service client: token header, batching, retry/backoff, error mapping."""

import asyncio
import json
import time
from collections.abc import Callable

import httpx
import pytest
from pydantic import SecretStr

from app.ai_client import (
    EMBED_BATCH_SIZE,
    EMBED_PATH,
    MAX_RETRIES,
    AiClient,
    AiServiceConfigError,
    AiServiceError,
    AiServiceStopped,
    batches,
)
from campus_common.config import Settings

TOKEN = "worker-test-token-91c2"


def _vector(i: int, dim: int = 1536) -> list[float]:
    v = [0.0] * dim
    v[i % dim] = 1.0
    return v


def _client(handler: Callable[[httpx.Request], httpx.Response], sleeps: list[float]) -> AiClient:
    async def fake_sleep(delay: float) -> None:
        sleeps.append(delay)

    return AiClient(
        "http://ai.internal:8001/",
        TOKEN,
        transport=httpx.MockTransport(handler),
        sleep=fake_sleep,
    )


def _ok_embed(request: httpx.Request) -> httpx.Response:
    texts = json.loads(request.content)["texts"]
    return httpx.Response(
        200,
        json={
            "data": {
                "model": "mock",
                "dim": 1536,
                "embeddings": [_vector(len(t)) for t in texts],
                "tokens": len(texts),
            }
        },
    )


def test_batches_respect_count_and_chars() -> None:
    assert batches([]) == []
    assert [len(b) for b in batches(["a"] * 70)] == [EMBED_BATCH_SIZE, EMBED_BATCH_SIZE, 6]
    assert [len(b) for b in batches(["x" * 25_000] * 5, max_chars=60_000)] == [2, 2, 1]


def test_token_required() -> None:
    with pytest.raises(AiServiceConfigError):
        AiClient("http://ai", "")
    with pytest.raises(AiServiceConfigError):
        AiClient.from_settings(Settings(internal_api_token=None, _env_file=None))  # type: ignore[call-arg]


async def test_model_info_and_embed_send_internal_token() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if request.method == "GET":
            return httpx.Response(
                200, json={"data": {"model": "mock", "dim": 1536, "ai_mode": "mock"}}
            )
        return _ok_embed(request)

    sleeps: list[float] = []
    async with _client(handler, sleeps) as client:
        info = await client.embed_model()
        result = await client.embed([f"t{i}" for i in range(EMBED_BATCH_SIZE + 3)])
    assert (info.model, info.dim, info.ai_mode) == ("mock", 1536, "mock")
    assert result.model == "mock" and result.dim == 1536
    assert len(result.vectors) == EMBED_BATCH_SIZE + 3
    assert result.requests == 2 and result.tokens == EMBED_BATCH_SIZE + 3
    assert all(str(r.url) == f"http://ai.internal:8001{EMBED_PATH}" for r in seen)
    assert all(r.headers["X-Internal-Token"] == TOKEN for r in seen)
    assert sleeps == []


async def test_retries_transient_failures_with_backoff() -> None:
    calls = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        if calls["n"] == 1:
            raise httpx.ConnectError("refused", request=request)
        if calls["n"] == 2:
            return httpx.Response(503, json={"error": {"code": "AI_UNAVAILABLE"}})
        if calls["n"] == 3:
            return httpx.Response(429, headers={"Retry-After": "7"}, json={})
        return _ok_embed(request)

    sleeps: list[float] = []
    async with _client(handler, sleeps) as client:
        result = await client.embed(["a"])
    assert len(result.vectors) == 1
    assert calls["n"] == 4
    assert 1.0 <= sleeps[0] <= 1.5 and 2.0 <= sleeps[1] <= 2.5 and sleeps[2] == 7.0


async def test_gives_up_after_max_retries() -> None:
    calls = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        raise httpx.ReadTimeout("slow", request=request)

    sleeps: list[float] = []
    async with _client(handler, sleeps) as client:
        with pytest.raises(AiServiceError) as exc_info:
            await client.embed(["a"])
    assert calls["n"] == MAX_RETRIES + 1
    assert len(sleeps) == MAX_RETRIES
    assert exc_info.value.status is None
    assert TOKEN not in str(exc_info.value)


@pytest.mark.parametrize(
    ("status", "code"), [(400, "VALIDATION_FAILED"), (403, "FORBIDDEN"), (500, "INTERNAL_ERROR")]
)
async def test_non_transient_errors_fail_immediately(status: int, code: str) -> None:
    calls = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        return httpx.Response(status, json={"error": {"code": code, "message": "x"}})

    sleeps: list[float] = []
    async with _client(handler, sleeps) as client:
        with pytest.raises(AiServiceError) as exc_info:
            await client.embed(["a"])
    assert calls["n"] == 1 and sleeps == []
    assert (exc_info.value.status, exc_info.value.code) == (status, code)


async def test_malformed_embed_response_is_rejected() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={"data": {"model": "mock", "dim": 1536, "embeddings": [[0.1, 0.2]], "tokens": 1}},
        )

    async with _client(handler, []) as client:
        with pytest.raises(AiServiceError):
            await client.embed(["a"])


async def test_from_settings_uses_ai_service_url() -> None:
    settings = Settings(  # type: ignore[call-arg]
        _env_file=None, ai_service_url="http://ai.svc:9000", internal_api_token=SecretStr(TOKEN)
    )
    async with AiClient.from_settings(settings) as client:
        assert str(client._http.base_url) == "http://ai.svc:9000"


@pytest.mark.parametrize("body", [b"<html>502 proxy page</html>", b"", b"\xff\xfe"])
async def test_non_json_200_is_an_ai_service_error(body: bytes) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=body, headers={"Content-Type": "text/html"})

    async with _client(handler, []) as client:
        with pytest.raises(AiServiceError) as exc_info:
            await client.embed_model()
    assert exc_info.value.status == 200
    assert "JSON" in str(exc_info.value)


# -- stop (SIGTERM) ------------------------------------------------------------


async def _wait_until(predicate: Callable[[], bool], timeout: float = 5.0) -> None:
    deadline = time.monotonic() + timeout
    while not predicate():
        assert time.monotonic() < deadline, "condition not reached"
        await asyncio.sleep(0.01)


async def test_stop_wakes_a_retry_wait_immediately() -> None:
    calls = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        return httpx.Response(503, headers={"Retry-After": "30"}, json={})

    stop = asyncio.Event()
    # real asyncio.sleep: without stop this would wait 30 s before the next attempt
    client = AiClient(
        "http://ai.internal", TOKEN, transport=httpx.MockTransport(handler), stop=stop
    )
    async with client:
        task = asyncio.create_task(client.embed(["a"]))
        await _wait_until(lambda: calls["n"] == 1)
        await asyncio.sleep(0.05)  # now in the 30 s Retry-After wait
        started = time.monotonic()
        stop.set()
        with pytest.raises(AiServiceStopped):
            await asyncio.wait_for(task, timeout=2)
    assert time.monotonic() - started < 1.0
    assert calls["n"] == 1  # no further attempt after stop


async def test_stop_cancels_an_in_flight_request() -> None:
    started = asyncio.Event()
    cancelled = asyncio.Event()

    async def slow(request: httpx.Request) -> httpx.Response:
        started.set()
        try:
            await asyncio.sleep(60)  # e.g. AI Service stuck until the 60 s read timeout
        except asyncio.CancelledError:
            cancelled.set()
            raise
        return _ok_embed(request)

    stop = asyncio.Event()
    client = AiClient("http://ai.internal", TOKEN, transport=httpx.MockTransport(slow), stop=stop)
    async with client:
        task = asyncio.create_task(client.embed(["a"]))
        await asyncio.wait_for(started.wait(), timeout=2)
        began = time.monotonic()
        stop.set()
        with pytest.raises(AiServiceStopped):
            await asyncio.wait_for(task, timeout=2)
    assert time.monotonic() - began < 1.0
    assert cancelled.is_set()


async def test_stop_already_set_sends_nothing_and_unset_stop_changes_nothing() -> None:
    calls = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        return _ok_embed(request)

    stop = asyncio.Event()
    client = AiClient(
        "http://ai.internal", TOKEN, transport=httpx.MockTransport(handler), stop=stop
    )
    async with client:
        assert len((await client.embed(["a", "b"])).vectors) == 2
        stop.set()
        with pytest.raises(AiServiceStopped):
            await client.embed(["c"])
    assert calls["n"] == 1
