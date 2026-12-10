"""Tests for GMS check runner, OpenAPI contract, secret safety, admin endpoint, and CLI."""

from __future__ import annotations

import json
import logging
import os
import subprocess
import sys
from collections.abc import AsyncIterator
from datetime import UTC
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import jsonschema
import pytest
import yaml
from fastapi.testclient import TestClient
from pydantic import SecretStr
from referencing import Registry, Resource
from referencing.jsonschema import DRAFT202012
from tests.fake_openai import FakeOpenAIServer

from app.llm.check import (
    MOCK_CONFIG_DETAIL,
    SKIPPED_NO_CONFIG_DETAIL,
    LlmCheckResult,
    run_llm_check,
)
from app.llm.check import (
    main as check_cli_main,
)
from app.llm.client import DEFAULT_EMBED_DIM, LiveLLMClient, MockLLMClient
from app.main import app
from campus_common import Settings, get_current_user, get_session, get_settings

REPO_ROOT = Path(__file__).resolve().parents[3]
AI_OPENAPI_PATH = REPO_ROOT / "docs" / "openapi" / "ai.yaml"
SENTINEL_API_KEY = "test-SENTINEL-not-a-real-key-7f3a9c"


def _load_openapi_validator(schema_name: str) -> jsonschema.Draft202012Validator:
    spec = yaml.safe_load(AI_OPENAPI_PATH.read_text(encoding="utf-8"))
    resource = Resource.from_contents(spec, default_specification=DRAFT202012)
    registry = Registry().with_resource("urn:cs-campus:ai-openapi", resource)
    return jsonschema.Draft202012Validator(
        {"$ref": f"urn:cs-campus:ai-openapi#/components/schemas/{schema_name}"},
        registry=registry,
        format_checker=jsonschema.FormatChecker(),
    )


def _clear_llm_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("LLM_MODE", raising=False)
    monkeypatch.delenv("LLM_MOCK_SCENARIO", raising=False)
    for key in (
        "LLM_BASE_URL",
        "LLM_API_KEY",
        "LLM_MODEL",
        "EMBED_MODEL",
    ):
        # Empty string overrides any value in local .env via Settings._empty_str_to_none.
        monkeypatch.setenv(key, "")


def _make_live_settings(api_key: str = SENTINEL_API_KEY) -> Settings:
    return Settings(
        _env_file=None,
        llm_mode="live",
        llm_base_url="https://gms.example.invalid/v1",
        llm_api_key=SecretStr(api_key),
        llm_model="gpt-4o-mini",
        embed_model="text-embedding-3-small",
        embed_dim=DEFAULT_EMBED_DIM,
    )


def _make_live_client(server: FakeOpenAIServer, api_key: str = SENTINEL_API_KEY) -> LiveLLMClient:
    return LiveLLMClient(
        base_url="https://gms.example.invalid/v1",
        api_key=SecretStr(api_key),
        model="gpt-4o-mini",
        embed_model="text-embedding-3-small",
        embed_dim=DEFAULT_EMBED_DIM,
        http_client=server.make_http_client(),
    )


# ---------------------------------------------------------------------------
# 1. run_llm_check scenarios
# ---------------------------------------------------------------------------


async def test_check_mock_mode_all_pass() -> None:
    settings = Settings(_env_file=None, llm_mode="mock", llm_mock_scenario="ok")
    result = await run_llm_check(settings=settings)

    assert result.ok is True
    assert result.llm_mode == "mock"
    assert result.checked_at.tzinfo is UTC
    assert result.checks.config.ok is True
    assert result.checks.config.detail == MOCK_CONFIG_DETAIL
    assert result.checks.connection.ok is True
    assert result.checks.chat.ok is True
    assert result.checks.streaming.ok is True
    assert result.checks.embedding.ok is True
    assert result.checks.embedding.actual_dimensions == DEFAULT_EMBED_DIM
    assert result.checks.embedding.expected_dimensions == DEFAULT_EMBED_DIM


async def test_check_mock_error_and_budget_scenarios() -> None:
    err_settings = Settings(_env_file=None, llm_mode="mock", llm_mock_scenario="error")
    err_res = await run_llm_check(settings=err_settings)
    assert err_res.ok is False
    assert err_res.checks.config.ok is True
    assert err_res.checks.connection.ok is False
    assert err_res.checks.chat.ok is False
    assert err_res.checks.streaming.ok is False
    assert err_res.checks.embedding.ok is True

    budget_settings = Settings(
        _env_file=None,
        llm_mode="mock",
        llm_mock_scenario="budget_exceeded",
    )
    budget_res = await run_llm_check(settings=budget_settings)
    assert budget_res.ok is False
    assert budget_res.checks.config.ok is True
    assert budget_res.checks.connection.ok is True
    assert budget_res.checks.chat.ok is False
    assert budget_res.checks.streaming.ok is False
    assert budget_res.checks.embedding.ok is True


async def test_check_live_missing_config_skips_remaining_checks() -> None:
    settings = Settings(
        _env_file=None,
        llm_mode="live",
        llm_base_url=None,
        llm_api_key=None,
        llm_model=None,
        embed_model=None,
    )
    result = await run_llm_check(settings=settings)

    assert result.ok is False
    assert result.llm_mode == "live"
    assert result.checks.config.ok is False
    for var_name in ("LLM_BASE_URL", "LLM_API_KEY", "LLM_MODEL", "EMBED_MODEL"):
        assert var_name in result.checks.config.detail

    for item in (
        result.checks.connection,
        result.checks.chat,
        result.checks.streaming,
        result.checks.embedding,
    ):
        assert item.ok is False
        assert item.detail == SKIPPED_NO_CONFIG_DETAIL
        assert item.latency_ms is None
    assert result.checks.embedding.actual_dimensions is None
    assert result.checks.embedding.expected_dimensions == DEFAULT_EMBED_DIM


async def test_check_live_fake_server_all_pass_and_fallback() -> None:
    server = FakeOpenAIServer()
    client = _make_live_client(server)
    closed = False
    original_aclose = client.aclose

    async def spy_aclose() -> None:
        nonlocal closed
        closed = True
        await original_aclose()

    client.aclose = spy_aclose  # type: ignore[method-assign]
    try:
        result = await run_llm_check(settings=_make_live_settings(), client=client)
        assert result.ok is True
        assert result.llm_mode == "live"
        assert "/models" in result.checks.connection.detail
        assert result.checks.embedding.actual_dimensions == DEFAULT_EMBED_DIM
        # Externally provided client MUST NOT be closed by run_llm_check.
        assert closed is False
    finally:
        await original_aclose()

    # Fallback when /models returns 404
    server_fb = FakeOpenAIServer(models_status=404)
    client_fb = _make_live_client(server_fb)
    try:
        res_fb = await run_llm_check(settings=_make_live_settings(), client=client_fb)
        assert res_fb.ok is True
        assert "최소 채팅" in res_fb.checks.connection.detail
    finally:
        await client_fb.aclose()


async def test_check_live_reasoning_server_rejecting_max_tokens_passes() -> None:
    server = FakeOpenAIServer(models_status=404, reject_max_tokens=True)
    client = _make_live_client(server)
    try:
        result = await run_llm_check(settings=_make_live_settings(), client=client)
        assert result.ok is True
        assert result.checks.config.ok is True
        assert result.checks.connection.ok is True
        assert result.checks.chat.ok is True
        assert result.checks.streaming.ok is True
        assert result.checks.embedding.ok is True

        chat_requests = [r for r in server.requests if r.path.endswith("/chat/completions")]
        # ping fallback + chat + streaming = 3 chat/completions calls
        assert len(chat_requests) == 3
        for req in chat_requests:
            body = req.body or {}
            assert "max_tokens" not in body
            assert "max_completion_tokens" not in body
            assert "temperature" not in body
    finally:
        await client.aclose()


async def test_check_live_embedding_mismatch_continues_other_checks() -> None:
    server = FakeOpenAIServer(embed_mode="reject_dimensions_return_3072")
    client = _make_live_client(server)
    try:
        result = await run_llm_check(settings=_make_live_settings(), client=client)
        assert result.ok is False
        assert result.checks.config.ok is True
        assert result.checks.connection.ok is True
        assert result.checks.chat.ok is True
        assert result.checks.streaming.ok is True
        assert result.checks.embedding.ok is False
        assert result.checks.embedding.actual_dimensions == 3072
        assert result.checks.embedding.expected_dimensions == DEFAULT_EMBED_DIM
        assert "3072" in result.checks.embedding.detail
        assert "halfvec" in result.checks.embedding.detail
    finally:
        await client.aclose()


async def test_check_continues_when_connection_fails() -> None:
    server = FakeOpenAIServer(models_status=500, chat_status=200)
    client = _make_live_client(server)
    try:
        result = await run_llm_check(settings=_make_live_settings(), client=client)
        assert result.ok is False
        assert result.checks.connection.ok is False
        assert result.checks.chat.ok is True
        assert result.checks.streaming.ok is True
        assert result.checks.embedding.ok is True
    finally:
        await client.aclose()


# ---------------------------------------------------------------------------
# 2. OpenAPI contract validation (docs/openapi/ai.yaml)
# ---------------------------------------------------------------------------


async def test_check_result_matches_openapi_schema() -> None:
    validator = _load_openapi_validator("LlmCheckResult")

    # Case 1: mock ok
    res_mock = await run_llm_check(
        settings=Settings(_env_file=None, llm_mode="mock", llm_mock_scenario="ok")
    )
    validator.validate(res_mock.model_dump(mode="json"))

    # Case 2: live missing config
    res_missing = await run_llm_check(
        settings=Settings(
            _env_file=None,
            llm_mode="live",
            llm_base_url=None,
            llm_api_key=None,
            llm_model=None,
            embed_model=None,
        )
    )
    validator.validate(res_missing.model_dump(mode="json"))

    # Case 3: live fake server all ok
    server_ok = FakeOpenAIServer()
    client_ok = _make_live_client(server_ok)
    try:
        res_live = await run_llm_check(settings=_make_live_settings(), client=client_ok)
        validator.validate(res_live.model_dump(mode="json"))
    finally:
        await client_ok.aclose()

    # Case 4: live embedding mismatch
    server_bad_dim = FakeOpenAIServer(embed_mode="reject_dimensions_return_3072")
    client_bad_dim = _make_live_client(server_bad_dim)
    try:
        res_dim = await run_llm_check(settings=_make_live_settings(), client=client_bad_dim)
        validator.validate(res_dim.model_dump(mode="json"))
    finally:
        await client_bad_dim.aclose()


# ---------------------------------------------------------------------------
# 3. Secret-leak proof
# ---------------------------------------------------------------------------


async def test_secret_key_never_leaks_in_client_logs_or_result(
    caplog: pytest.LogCaptureFixture,
) -> None:
    # Adversarial upstream server echoes Authorization header inside HTTP 500 error body.
    failing_server = FakeOpenAIServer(
        models_status=500,
        chat_status=500,
        embed_status=500,
        echo_auth_in_error=True,
    )
    client = _make_live_client(failing_server, api_key=SENTINEL_API_KEY)
    live_settings = _make_live_settings(api_key=SENTINEL_API_KEY)

    try:
        assert SENTINEL_API_KEY not in repr(client)
        assert SENTINEL_API_KEY not in repr(live_settings)

        with caplog.at_level(logging.DEBUG):
            result = await run_llm_check(settings=live_settings, client=client)

            try:
                await client.chat([{"role": "user", "content": "trigger error"}])
            except Exception as exc:
                assert SENTINEL_API_KEY not in str(exc)
                assert SENTINEL_API_KEY not in repr(exc)

        result_json = json.dumps(result.model_dump(mode="json"), ensure_ascii=False)
        assert SENTINEL_API_KEY not in result_json
        assert SENTINEL_API_KEY not in caplog.text
    finally:
        await client.aclose()


def test_secret_key_never_leaks_in_cli_output(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _clear_llm_env(monkeypatch)
    monkeypatch.setenv("LLM_MODE", "live")
    monkeypatch.setenv("LLM_API_KEY", SENTINEL_API_KEY)
    get_settings.cache_clear()
    try:
        exit_code_table = check_cli_main([])
        captured_table = capsys.readouterr()
        assert exit_code_table == 1
        assert SENTINEL_API_KEY not in captured_table.out
        assert SENTINEL_API_KEY not in captured_table.err

        exit_code_json = check_cli_main(["--json"])
        captured_json = capsys.readouterr()
        assert exit_code_json == 1
        assert SENTINEL_API_KEY not in captured_json.out
        assert SENTINEL_API_KEY not in captured_json.err
    finally:
        get_settings.cache_clear()


# ---------------------------------------------------------------------------
# 4. Endpoint tests: GET /ai/v1/admin/llm-check
# ---------------------------------------------------------------------------


def test_admin_llm_check_endpoint_auth_and_contract(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _clear_llm_env(monkeypatch)
    monkeypatch.setenv("LLM_MODE", "mock")
    monkeypatch.setenv("LLM_MOCK_SCENARIO", "ok")
    get_settings.cache_clear()

    async def dummy_session() -> AsyncIterator[Any]:
        yield None

    client = TestClient(app)
    try:
        # 1) No token -> 401 AUTH_REQUIRED (real get_current_user_optional path, DB-independent)
        app.dependency_overrides[get_session] = dummy_session
        res_unauth = client.get("/ai/v1/admin/llm-check")
        assert res_unauth.status_code == 401
        assert res_unauth.json()["error"]["code"] == "AUTH_REQUIRED"

        # 2) Non-admin user -> 403 FORBIDDEN
        app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(
            id=1, role="researcher"
        )
        res_forbidden = client.get("/ai/v1/admin/llm-check")
        assert res_forbidden.status_code == 403
        assert res_forbidden.json()["error"]["code"] == "FORBIDDEN"

        # 3) Admin user -> 200 + matches OpenAPI LlmCheckResponse schema
        app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(id=2, role="admin")
        res_ok = client.get("/ai/v1/admin/llm-check")
        assert res_ok.status_code == 200
        body = res_ok.json()
        _load_openapi_validator("LlmCheckResponse").validate(body)
        assert body["data"]["ok"] is True
        assert body["data"]["llm_mode"] == "mock"
    finally:
        app.dependency_overrides.clear()
        get_settings.cache_clear()


# ---------------------------------------------------------------------------
# 5. CLI tests: python -m app.llm.check
# ---------------------------------------------------------------------------


def test_cli_mock_mode_exit_0_and_json_contract(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _clear_llm_env(monkeypatch)
    monkeypatch.setenv("LLM_MODE", "mock")
    monkeypatch.setenv("LLM_MOCK_SCENARIO", "ok")
    get_settings.cache_clear()
    try:
        code_table = check_cli_main([])
        out_table = capsys.readouterr().out
        assert code_table == 0
        assert "LLM 모드: mock" in out_table
        assert "PASS" in out_table

        code_json = check_cli_main(["--json"])
        out_json = capsys.readouterr().out
        assert code_json == 0
        parsed = json.loads(out_json)
        _load_openapi_validator("LlmCheckResult").validate(parsed)
        assert parsed["ok"] is True
    finally:
        get_settings.cache_clear()


def test_cli_live_without_config_exit_1_subprocess() -> None:
    env = dict(os.environ)
    env["LLM_MODE"] = "live"
    env["LLM_BASE_URL"] = ""
    env["LLM_API_KEY"] = ""
    env["LLM_MODEL"] = ""
    env["EMBED_MODEL"] = ""

    proc = subprocess.run(
        [sys.executable, "-m", "app.llm.check", "--json"],
        cwd=REPO_ROOT / "services" / "ai",
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 1, proc.stderr
    parsed = json.loads(proc.stdout)
    _load_openapi_validator("LlmCheckResult").validate(parsed)
    assert parsed["ok"] is False
    assert parsed["checks"]["config"]["ok"] is False
    assert parsed["checks"]["connection"]["detail"] == SKIPPED_NO_CONFIG_DETAIL


async def test_run_llm_check_closes_only_internally_created_client(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    closed_count = 0

    class TrackingMockClient(MockLLMClient):
        async def aclose(self) -> None:
            nonlocal closed_count
            closed_count += 1

    monkeypatch.setattr("app.llm.check.get_llm_client", lambda _cfg: TrackingMockClient())
    res = await run_llm_check(settings=Settings(_env_file=None, llm_mode="mock"))
    assert isinstance(res, LlmCheckResult)
    assert res.ok is True
    assert closed_count == 1


async def test_check_streaming_stops_after_first_token_and_closes_stream() -> None:
    import asyncio

    from app.llm.check import _check_streaming
    from app.llm.client import StreamChunk

    stream_closed = False

    class SlowTailClient:
        mode = "live"

        async def stream_chat(
            self,
            _messages: Any,
            **_kwargs: Any,
        ) -> AsyncIterator[StreamChunk]:
            nonlocal stream_closed
            try:
                yield StreamChunk(text="OK", done=False)
                await asyncio.sleep(5.0)
                yield StreamChunk(text="", done=True, tokens_in=1, tokens_out=1, model="m")
            finally:
                stream_closed = True

    item = await _check_streaming(SlowTailClient(), timeout_sec=0.2)  # type: ignore[arg-type]
    assert item.ok is True
    assert item.latency_ms is not None
    assert item.latency_ms < 200
    assert stream_closed is True
