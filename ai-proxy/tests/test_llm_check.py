"""Tests for GET /internal/llm-check and CLI `python -m app.check` (no secret/URL leaks)."""

from __future__ import annotations

import json
import secrets

import pytest
from httpx import AsyncClient

from app.check import format_check_table, main, run_llm_check
from app.config import get_settings, reset_settings_cache
from app.llm import LiveLLMClient
from tests.fake_openai import FakeOpenAIServer


async def _noop_sleep(_sec: float) -> None:
    return None


async def test_llm_check_endpoint_mock_mode(
    api_client: AsyncClient,
    proxy_env: dict[str, str],
) -> None:
    resp = await api_client.get(
        "/internal/llm-check",
        headers={"X-Internal-Token": proxy_env["token"]},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["ok"] is True
    assert body["ai_mode"] == "mock"
    names = [c["name"] for c in body["checks"]]
    assert names == ["config", "connection", "chat", "streaming", "embedding"]
    assert body["checks"][0]["skipped"] is True
    assert body["checks"][4]["expected_dimensions"] == 1536
    assert body["checks"][4]["actual_dimensions"] == 1536


async def test_llm_check_live_all_pass_and_never_exposes_secrets_or_url(
    proxy_env: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    secret_key = secrets.token_urlsafe(24)
    secret_url = "https://gms-secret-host.internal/v1"
    monkeypatch.setenv("LLM_MODE", "live")
    monkeypatch.setenv("LLM_BASE_URL", secret_url)
    monkeypatch.setenv("LLM_API_KEY", secret_key)
    monkeypatch.setenv("LLM_MODEL", "gpt-4o-mini")
    monkeypatch.setenv("EMBED_MODEL", "text-embedding-3-small")
    reset_settings_cache()

    server = FakeOpenAIServer(models_status=404)  # also exercises /models -> chat fallback
    live_client = LiveLLMClient(
        base_url=secret_url,
        api_key=secret_key,
        model="gpt-4o-mini",
        embed_model="text-embedding-3-small",
        embed_dim=1536,
        max_retries=0,
        sleep=_noop_sleep,
        http_client=server.make_http_client(),
    )
    try:
        result = await run_llm_check(get_settings(), client=live_client)
    finally:
        await live_client.aclose()

    assert result.ok is True
    assert result.ai_mode == "live"
    assert [c.name for c in result.checks] == [
        "config",
        "connection",
        "chat",
        "streaming",
        "embedding",
    ]
    assert all(c.ok for c in result.checks)

    serialized = json.dumps(result.model_dump(mode="json"), ensure_ascii=False)
    table = format_check_table(result)
    for text in (serialized, table):
        assert secret_key not in text
        assert secret_url not in text
        assert "gms-secret-host" not in text


async def test_llm_check_live_missing_config_skips_downstream_checks(
    proxy_env: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("LLM_MODE", "live")
    monkeypatch.delenv("LLM_API_KEY", raising=False)
    reset_settings_cache()

    result = await run_llm_check(get_settings())
    assert result.ok is False
    by_name = {c.name: c for c in result.checks}
    assert by_name["config"].ok is False
    assert "LLM_API_KEY=없음" in by_name["config"].detail
    for name in ("connection", "chat", "streaming", "embedding"):
        assert by_name[name].ok is False
        assert by_name[name].skipped is True


def test_cli_main_mock_json_and_table(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setenv("LLM_MODE", "mock")
    monkeypatch.setenv("LLM_MOCK_SCENARIO", "ok")
    reset_settings_cache()

    rc_json = main(["--json"])
    assert rc_json == 0
    parsed = json.loads(capsys.readouterr().out)
    assert parsed["ok"] is True
    assert len(parsed["checks"]) == 5

    rc_table = main([])
    assert rc_table == 0
    out = capsys.readouterr().out
    assert "PASS" in out and "embedding" in out
