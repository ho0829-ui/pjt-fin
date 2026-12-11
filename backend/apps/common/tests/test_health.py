from __future__ import annotations

import pytest
from django.test import Client, override_settings

from apps.common import health as health_checks


def test_health_returns_ok_envelope(client: Client, monkeypatch: pytest.MonkeyPatch) -> None:
    def _must_not_run() -> None:
        raise AssertionError("Liveness endpoint must not touch DB or Redis")

    monkeypatch.setattr(health_checks, "check_database", _must_not_run)
    monkeypatch.setattr(health_checks, "check_redis", _must_not_run)

    response = client.get("/api/v1/health")

    assert response.status_code == 200
    assert response.json() == {"data": {"status": "ok"}, "meta": {}}
    assert response["X-Request-ID"].startswith("tr_")


def test_health_trailing_slash_returns_404_json(client: Client) -> None:
    response = client.get("/api/v1/health/")

    assert response.status_code == 404
    body = response.json()
    assert body["error"]["code"] == "NOT_FOUND"
    assert body["error"]["trace_id"] == response["X-Request-ID"]


@override_settings(ALLOWED_HOSTS=["api.campus.example"], SECURE_SSL_REDIRECT=True)
def test_health_short_circuits_allowed_hosts_and_ssl_redirect(client: Client) -> None:
    response = client.get("/api/v1/health", HTTP_HOST="127.0.0.1")

    assert response.status_code == 200
    assert response.json() == {"data": {"status": "ok"}, "meta": {}}
    assert response["X-Request-ID"].startswith("tr_")


@pytest.mark.django_db
def test_health_ready_returns_ok_when_dependencies_healthy(client: Client) -> None:
    response = client.get("/api/v1/health/ready")

    assert response.status_code == 200
    assert response.json() == {"data": {"status": "ok"}, "meta": {}}


@pytest.mark.django_db
def test_health_ready_returns_503_with_minimal_failed_details_when_redis_fails(
    client: Client,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def _fail_redis() -> None:
        raise ConnectionError("redis unreachable")

    monkeypatch.setattr(health_checks, "check_redis", _fail_redis)

    response = client.get("/api/v1/health/ready")

    assert response.status_code == 503
    body = response.json()
    err = body["error"]
    assert err["code"] == "SERVICE_UNAVAILABLE"
    assert err["message"]
    assert err["details"] == {"failed": ["redis"]}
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
    assert body["error"]["details"] == {"failed": ["database"]}
    assert body["error"]["trace_id"]


@pytest.mark.django_db
def test_health_ready_caches_result_for_two_seconds(
    client: Client,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls = {"db": 0, "redis": 0}

    def _ok_db() -> None:
        calls["db"] += 1

    def _ok_redis() -> None:
        calls["redis"] += 1

    monkeypatch.setattr(health_checks, "check_database", _ok_db)
    monkeypatch.setattr(health_checks, "check_redis", _ok_redis)

    r1 = client.get("/api/v1/health/ready")
    r2 = client.get("/api/v1/health/ready")

    assert r1.status_code == 200
    assert r2.status_code == 200
    assert calls == {"db": 1, "redis": 1}
