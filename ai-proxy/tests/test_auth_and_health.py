"""Tests for internal token authentication, startup fail-closed checks, and /health."""

from __future__ import annotations

import logging
import secrets

import pytest
from httpx import AsyncClient

from app.config import get_settings, load_settings, reset_settings_cache
from app.main import app, lifespan


@pytest.mark.parametrize(
    ("method", "path", "body"),
    [
        ("GET", "/internal/embed", None),
        ("POST", "/internal/embed", {"texts": ["hello"], "purpose": "content"}),
        ("POST", "/internal/chat", {"messages": [{"role": "user", "content": "hi"}]}),
        ("POST", "/internal/chat/stream", {"messages": [{"role": "user", "content": "hi"}]}),
        ("GET", "/internal/llm-check", None),
    ],
)
@pytest.mark.parametrize(
    "headers",
    [
        {},
        {"X-Internal-Token": "wrong-token"},
        {"Authorization": "Bearer wrong-token"},
    ],
)
async def test_internal_routes_reject_missing_or_wrong_token(
    api_client: AsyncClient,
    method: str,
    path: str,
    body: dict | None,
    headers: dict[str, str],
) -> None:
    req_id = f"tr_{secrets.token_hex(8)}"
    resp = await api_client.request(
        method,
        path,
        json=body,
        headers={**headers, "X-Request-ID": req_id},
    )
    assert resp.status_code == 403
    assert resp.headers["X-Request-ID"] == req_id
    payload = resp.json()
    assert payload["error"]["code"] == "FORBIDDEN"
    assert payload["error"]["trace_id"] == req_id


async def test_empty_token_blocks_internal_in_dev_and_logs_warning_once(
    api_client: AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    monkeypatch.setenv("ENV", "dev")
    monkeypatch.setenv("INTERNAL_API_TOKEN", "")
    reset_settings_cache()

    with caplog.at_level(logging.WARNING, logger="app.main"):
        async with lifespan(app):
            resp = await api_client.get("/internal/embed", headers={"X-Internal-Token": ""})
            assert resp.status_code == 403
            assert resp.json()["error"]["code"] == "FORBIDDEN"

            health = await api_client.get("/health")
            assert health.status_code == 200
            assert health.json() == {
                "status": "ok",
                "llm_mode": "mock",
                "internal_token_configured": False,
            }

    warns = [r for r in caplog.records if "INTERNAL_API_TOKEN is empty" in r.message]
    assert len(warns) == 1


def test_prod_startup_refuses_empty_token_and_missing_live_budget(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("ENV", "prod")
    monkeypatch.setenv("INTERNAL_API_TOKEN", "")
    monkeypatch.setenv("LLM_MODE", "mock")
    with pytest.raises(RuntimeError, match="INTERNAL_API_TOKEN"):
        load_settings().validate_startup()

    # Prod + live requires positive AI_DAILY_BUDGET_TOKENS
    monkeypatch.setenv("INTERNAL_API_TOKEN", secrets.token_urlsafe(24))
    monkeypatch.setenv("LLM_MODE", "live")
    monkeypatch.delenv("AI_DAILY_BUDGET_TOKENS", raising=False)
    with pytest.raises(RuntimeError, match="AI_DAILY_BUDGET_TOKENS"):
        load_settings().validate_startup()

    monkeypatch.setenv("AI_DAILY_BUDGET_TOKENS", "0")
    with pytest.raises(RuntimeError, match="AI_DAILY_BUDGET_TOKENS"):
        load_settings().validate_startup()

    monkeypatch.setenv("AI_DAILY_BUDGET_TOKENS", "100000")
    load_settings().validate_startup()


async def test_health_exposes_no_secrets(
    api_client: AsyncClient,
    proxy_env: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake_api_key = secrets.token_urlsafe(24)
    monkeypatch.setenv("LLM_API_KEY", fake_api_key)
    monkeypatch.setenv("LLM_BASE_URL", "https://secret-gms.internal/v1")
    reset_settings_cache()

    resp = await api_client.get("/health")
    assert resp.status_code == 200
    body = resp.json()
    assert body == {
        "status": "ok",
        "llm_mode": "mock",
        "internal_token_configured": True,
    }
    raw_text = resp.text
    assert proxy_env["token"] not in raw_text
    assert fake_api_key not in raw_text
    assert "secret-gms.internal" not in raw_text
    assert fake_api_key not in repr(get_settings())
