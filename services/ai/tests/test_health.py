import pytest
from fastapi.testclient import TestClient

from app.main import app
from campus_common import get_settings


def test_ai_health(monkeypatch: pytest.MonkeyPatch) -> None:
    get_settings.cache_clear()
    client = TestClient(app)
    response = client.get("/ai/v1/health")
    assert response.status_code == 200
    body = response.json()
    assert body["data"]["status"] == "ok"
    assert body["data"]["service"] == "ai"
    assert body["data"]["llm_mode"] in {"mock", "live"}
    assert "llm_api_key" not in body["data"]
    assert response.headers["X-Trace-Id"].startswith("tr_")

    # Verify llm_mode is read dynamically at request time
    monkeypatch.setenv("LLM_MODE", "live")
    get_settings.cache_clear()
    try:
        live_res = client.get("/ai/v1/health")
        assert live_res.status_code == 200
        assert live_res.json()["data"]["llm_mode"] == "live"
    finally:
        get_settings.cache_clear()


def test_ai_unknown_path_returns_404_json() -> None:
    client = TestClient(app)
    response = client.get("/ai/v1/does-not-exist")
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "NOT_FOUND"
    assert response.json()["error"]["trace_id"] == response.headers["X-Trace-Id"]
