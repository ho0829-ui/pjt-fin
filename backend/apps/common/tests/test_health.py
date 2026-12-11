from __future__ import annotations

import pytest
from django.test import Client

from apps.common import health as health_checks


def test_health_returns_ok_envelope(client: Client, monkeypatch: pytest.MonkeyPatch) -> None:
    def _must_not_run() -> None:
        raise AssertionError("Liveness endpoint must not touch DB or Redis")

    monkeypatch.setattr(health_checks, "check_database", _must_not_run)
    monkeypatch.setattr(health_checks, "check_redis", _must_not_run)

    response = client.get("/api/v1/health")

    assert response.status_code == 200
    assert response.json() == {"data": {"status": "ok"}, "meta": {}}
    assert response["X-Request-ID"]


@pytest.mark.django_db
def test_health_ready_returns_ok_when_dependencies_healthy(client: Client) -> None:
    response = client.get("/api/v1/health/ready")

    assert response.status_code == 200
    body = response.json()
    assert body["data"]["status"] == "ok"
    assert body["data"]["checks"] == {"database": "ok", "redis": "ok"}
    assert body["meta"] == {}


@pytest.mark.django_db
def test_health_ready_returns_503_when_redis_fails(
    client: Client,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def _fail_redis() -> None:
        raise ConnectionError("redis unreachable")

    monkeypatch.setattr(health_checks, "check_redis", _fail_redis)

    response = client.get("/api/v1/health/ready")

    assert response.status_code == 503
    body = response.json()
    assert "error" in body
    err = body["error"]
    assert err["code"] == "SERVICE_UNAVAILABLE"
    assert err["message"]
    assert "redis" in err["details"]["failed"]
    assert err["details"]["checks"]["redis"] == "unavailable"
    assert err["details"]["checks"]["database"] == "ok"
    assert err["trace_id"] == response["X-Request-ID"]


@pytest.mark.django_db
def test_health_ready_returns_503_when_database_fails(
    client: Client,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def _fail_db() -> None:
        raise RuntimeError("db unreachable")

    monkeypatch.setattr(health_checks, "check_database", _fail_db)

    response = client.get("/api/v1/health/ready")

    assert response.status_code == 503
    body = response.json()
    assert body["error"]["code"] == "SERVICE_UNAVAILABLE"
    assert "database" in body["error"]["details"]["failed"]
    assert body["error"]["trace_id"]
