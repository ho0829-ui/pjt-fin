from fastapi.testclient import TestClient

from app.main import DOMAIN_ROUTERS, app

EXPECTED_CORE_DOMAINS = {
    "auth",
    "me",
    "my_lab",
    "campus",
    "experiments",
    "questions",
    "advisor",
    "library",
    "lounge",
    "conference",
    "golden_bell",
    "control_room",
    "content_admin",
}


def test_core_health() -> None:
    client = TestClient(app)
    response = client.get("/api/v1/health")
    assert response.status_code == 200
    assert response.json() == {
        "data": {
            "status": "ok",
            "service": "core",
        }
    }
    assert response.headers["X-Trace-Id"].startswith("tr_")


def test_core_registers_all_13_domain_routers() -> None:
    assert set(DOMAIN_ROUTERS.keys()) == EXPECTED_CORE_DOMAINS
    assert len(DOMAIN_ROUTERS) == 13


def test_core_unknown_path_returns_404_json() -> None:
    client = TestClient(app)
    response = client.get(
        "/api/v1/nonexistent-endpoint",
        headers={"X-Trace-Id": "tr-core-404"},
    )
    assert response.status_code == 404
    assert response.headers["X-Trace-Id"] == "tr-core-404"
    body = response.json()
    assert body["error"]["code"] == "NOT_FOUND"
    assert body["error"]["details"] == {}
    assert body["error"]["trace_id"] == "tr-core-404"
