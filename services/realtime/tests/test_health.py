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
