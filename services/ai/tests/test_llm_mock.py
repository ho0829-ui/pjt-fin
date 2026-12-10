"""Unit tests for MockLLMClient, estimate_tokens, and get_llm_client factory."""

from __future__ import annotations

import logging
import math

import pytest

from app.llm.client import (
    DEFAULT_EMBED_DIM,
    LLMBudgetExceededError,
    LLMClient,
    LLMConfigError,
    LLMUnavailableError,
    MockLLMClient,
    estimate_tokens,
    get_llm_client,
)
from campus_common.config import Settings, get_settings


def test_estimate_tokens_formula() -> None:
    assert estimate_tokens("") == 1
    assert estimate_tokens("a") == 1
    assert estimate_tokens("ab") == 1
    assert estimate_tokens("abc") == 2
    assert estimate_tokens("abcd") == 2
    assert estimate_tokens("운영체제 스케줄링") == math.ceil(len("운영체제 스케줄링") / 2)


async def test_mock_embed_deterministic_unit_vector() -> None:
    client = MockLLMClient(scenario="ok")
    assert isinstance(client, LLMClient)
    assert client.mode == "mock"

    res1 = await client.embed(["CPU scheduling RR", "TCP congestion control"])
    res2 = await client.embed(["CPU scheduling RR", "TCP congestion control"])

    assert res1.model == "mock"
    assert len(res1.vectors) == 2
    assert res1.vectors[0] == res2.vectors[0]
    assert res1.vectors[1] == res2.vectors[1]
    assert res1.vectors[0] != res1.vectors[1]

    for vec in res1.vectors:
        assert len(vec) == DEFAULT_EMBED_DIM
        l2_norm = math.sqrt(sum(v * v for v in vec))
        assert l2_norm == pytest.approx(1.0, abs=1e-9)

    empty = await client.embed([])
    assert empty.vectors == []
    assert empty.tokens == 0


async def test_mock_chat_and_stream_ok_order_and_determinism() -> None:
    sleeps: list[float] = []

    async def fake_sleep(delay: float) -> None:
        sleeps.append(delay)

    client = MockLLMClient(scenario="ok", sleep=fake_sleep)
    messages = [
        {"role": "system", "content": "CS 조교"},
        {"role": "user", "content": "왜 RR이 SJF보다 느려?"},
    ]

    chat_res1 = await client.chat(messages)
    chat_res2 = await client.chat(messages)
    assert chat_res1 == chat_res2
    assert chat_res1.text
    assert chat_res1.tokens_in >= 1
    assert chat_res1.tokens_out == estimate_tokens(chat_res1.text)
    assert chat_res1.model == "mock"

    other_res = await client.chat([{"role": "user", "content": "B-Tree란?"}])
    assert other_res.text != chat_res1.text

    chunks = [chunk async for chunk in client.stream_chat(messages)]
    assert len(chunks) >= 2
    text_chunks = chunks[:-1]
    final_chunk = chunks[-1]

    assert all(not c.done and c.text for c in text_chunks)
    assert final_chunk.done is True
    assert final_chunk.text == ""
    assert final_chunk.tokens_in == chat_res1.tokens_in
    assert final_chunk.tokens_out == chat_res1.tokens_out
    assert final_chunk.model == "mock"
    assert "".join(c.text for c in text_chunks) == chat_res1.text
    assert sleeps and all(delay <= 0.03 for delay in sleeps)
    assert await client.ping() == 0


async def test_mock_slow_applies_configured_delays_without_real_sleep() -> None:
    sleeps: list[float] = []

    async def fake_sleep(delay: float) -> None:
        sleeps.append(delay)

    client = MockLLMClient(scenario="slow", sleep=fake_sleep)
    messages = [{"role": "user", "content": "로딩 테스트"}]

    chunks = [chunk async for chunk in client.stream_chat(messages)]
    assert chunks[-1].done is True
    assert len(sleeps) >= 2
    assert sleeps[0] == pytest.approx(3.0)
    assert all(d == pytest.approx(0.3) for d in sleeps[1:])

    sleeps.clear()
    await client.chat(messages)
    assert sleeps == [pytest.approx(3.0)]

    sleeps.clear()
    embed_res = await client.embed(["no delay for embed"])
    assert sleeps == []
    assert len(embed_res.vectors[0]) == DEFAULT_EMBED_DIM
    assert await client.ping() == 0


async def test_mock_error_scenario_behavior() -> None:
    client = MockLLMClient(scenario="error")
    messages = [{"role": "user", "content": "에러 확인"}]

    with pytest.raises(LLMUnavailableError) as chat_exc:
        await client.chat(messages)
    assert chat_exc.value.status == 503
    assert chat_exc.value.code.value == "AI_UNAVAILABLE"

    with pytest.raises(LLMUnavailableError) as stream_exc:
        _ = [chunk async for chunk in client.stream_chat(messages)]
    assert stream_exc.value.status == 503
    assert stream_exc.value.code.value == "AI_UNAVAILABLE"

    with pytest.raises(LLMUnavailableError) as ping_exc:
        await client.ping()
    assert ping_exc.value.status == 503
    assert ping_exc.value.code.value == "AI_UNAVAILABLE"

    # Embedding still succeeds so content pipeline dev is never blocked.
    embed_res = await client.embed(["still works"])
    assert len(embed_res.vectors[0]) == DEFAULT_EMBED_DIM


async def test_mock_budget_exceeded_scenario_behavior() -> None:
    client = MockLLMClient(scenario="budget_exceeded")
    messages = [{"role": "user", "content": "예산 초과 확인"}]

    with pytest.raises(LLMBudgetExceededError) as chat_exc:
        await client.chat(messages)
    assert chat_exc.value.status == 429
    assert chat_exc.value.code.value == "AI_BUDGET_EXCEEDED"

    with pytest.raises(LLMBudgetExceededError) as stream_exc:
        _ = [chunk async for chunk in client.stream_chat(messages)]
    assert stream_exc.value.status == 429
    assert stream_exc.value.code.value == "AI_BUDGET_EXCEEDED"

    # Server is alive; only budget is exceeded.
    assert await client.ping() == 0
    embed_res = await client.embed(["still works"])
    assert len(embed_res.vectors[0]) == DEFAULT_EMBED_DIM


def test_get_llm_client_factory_and_missing_live_config(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    monkeypatch.setenv("LLM_MODE", "mock")
    monkeypatch.setenv("LLM_MOCK_SCENARIO", "slow")
    get_settings.cache_clear()
    try:
        c1 = get_llm_client()
        c2 = get_llm_client()
        assert isinstance(c1, MockLLMClient)
        assert isinstance(c2, MockLLMClient)
        assert c1 is not c2
        assert c1.scenario == "slow"
    finally:
        get_settings.cache_clear()

    live_missing = Settings(
        _env_file=None,
        llm_mode="live",
        llm_base_url=None,
        llm_api_key=None,
        llm_model="gpt-4o-mini",
        embed_model=None,
    )
    with caplog.at_level(logging.ERROR):
        with pytest.raises(LLMConfigError) as exc_info:
            get_llm_client(live_missing)

    err = exc_info.value
    assert err.status == 500
    assert err.code.value == "INTERNAL_ERROR"
    assert err.missing == ("LLM_BASE_URL", "LLM_API_KEY", "EMBED_MODEL")
    # Public HTTP message and details must stay generic (no env var names leaked).
    assert "LLM_API_KEY" not in err.message
    assert "LLM_BASE_URL" not in err.message
    assert err.details == {}
    # Server log records missing env var names only.
    assert "LLM_BASE_URL" in caplog.text
    assert "LLM_API_KEY" in caplog.text
    assert "EMBED_MODEL" in caplog.text


async def test_mock_mode_always_reports_mock_model_names_regardless_of_env(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("LLM_MODE", "mock")
    monkeypatch.setenv("LLM_MOCK_SCENARIO", "ok")
    monkeypatch.setenv("LLM_MODEL", "gpt-4o-mini")
    monkeypatch.setenv("EMBED_MODEL", "text-embedding-3-small")
    get_settings.cache_clear()
    try:
        client = get_llm_client()
        assert isinstance(client, MockLLMClient)

        embed_res = await client.embed(["hello"])
        assert embed_res.model == "mock"

        chat_res = await client.chat([{"role": "user", "content": "hello"}])
        assert chat_res.model == "mock"

        chunks = [c async for c in client.stream_chat([{"role": "user", "content": "hello"}])]
        assert chunks[-1].done is True
        assert chunks[-1].model == "mock"
    finally:
        get_settings.cache_clear()
