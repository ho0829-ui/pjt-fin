from fastapi.testclient import TestClient

from app.main import app


def test_realtime_health() -> None:
    client = TestClient(app)
    response = client.get("/rt/v1/health")
    assert response.status_code == 200
    assert response.json() == {
        "data": {
            "status": "ok",
            "service": "realtime",
        }
    }
    assert response.headers["X-Trace-Id"].startswith("tr_")


def test_realtime_unknown_path_returns_404_json() -> None:
    client = TestClient(app)
    response = client.get("/rt/v1/does-not-exist")
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "NOT_FOUND"
    assert response.json()["error"]["trace_id"] == response.headers["X-Trace-Id"]
