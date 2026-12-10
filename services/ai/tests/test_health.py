from fastapi.testclient import TestClient

from app.main import app
from campus_common import get_settings


def test_ai_health() -> None:
    get_settings.cache_clear()
    client = TestClient(app)
    response = client.get("/ai/v1/health")
    assert response.status_code == 200
    body = response.json()
    assert body["data"]["status"] == "ok"
    assert body["data"]["service"] == "ai"
    assert body["data"]["llm_mode"] in {"mock", "live"}
    assert "llm_api_key" not in body["data"]
