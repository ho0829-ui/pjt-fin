from __future__ import annotations

import json

import pytest
from django.test import Client, override_settings


@override_settings(ROOT_URLCONF="apps.common.tests.test_urls")
def test_success_response_is_wrapped_in_envelope(client: Client) -> None:
    response = client.get("/api/v1/_test/sample")

    assert response.status_code == 200
    assert response.json() == {"data": {"hello": "world"}, "meta": {}}
    assert response["X-Request-ID"].startswith("tr_")


@override_settings(ROOT_URLCONF="apps.common.tests.test_urls")
def test_204_response_has_empty_body(client: Client) -> None:
    response = client.delete("/api/v1/_test/sample")

    assert response.status_code == 204
    assert response.content == b""


@override_settings(ROOT_URLCONF="apps.common.tests.test_urls")
def test_missing_api_route_returns_404_not_found(client: Client) -> None:
    response = client.get("/api/v1/does-not-exist")

    assert response.status_code == 404
    body = response.json()
    assert body["error"]["code"] == "NOT_FOUND"
    assert body["error"]["message"]
    assert body["error"]["details"] == {}
    assert body["error"]["trace_id"] == response["X-Request-ID"]


@override_settings(ROOT_URLCONF="apps.common.tests.test_urls")
def test_disallowed_method_returns_405_validation_failed(client: Client) -> None:
    response = client.put("/api/v1/_test/sample")

    assert response.status_code == 405
    body = response.json()
    assert body["error"]["code"] == "VALIDATION_FAILED"
    assert body["error"]["trace_id"] == response["X-Request-ID"]


@override_settings(ROOT_URLCONF="apps.common.tests.test_urls")
def test_validation_error_returns_400_with_field_details(client: Client) -> None:
    response = client.post(
        "/api/v1/_test/sample",
        data=json.dumps({"title": "a", "count": 0}),
        content_type="application/json",
    )

    assert response.status_code == 400
    body = response.json()
    assert body["error"]["code"] == "VALIDATION_FAILED"
    assert "title" in body["error"]["details"]
    assert "count" in body["error"]["details"]
    assert body["error"]["trace_id"] == response["X-Request-ID"]


@override_settings(ROOT_URLCONF="apps.common.tests.test_urls")
def test_conflict_exception_returns_409(client: Client) -> None:
    response = client.post("/api/v1/_test/conflict")

    assert response.status_code == 409
    body = response.json()
    assert body["error"]["code"] == "EMAIL_TAKEN"
    assert body["error"]["details"] == {"email": "duplicate"}
    assert body["error"]["trace_id"] == response["X-Request-ID"]


@override_settings(ROOT_URLCONF="apps.common.tests.test_urls")
def test_rate_limited_exception_returns_429_with_retry_after(client: Client) -> None:
    response = client.get("/api/v1/_test/rate-limit")

    assert response.status_code == 429
    assert response["Retry-After"] == "45"
    body = response.json()
    assert body["error"]["code"] == "RATE_LIMITED"
    assert body["error"]["trace_id"] == response["X-Request-ID"]


@override_settings(ROOT_URLCONF="apps.common.tests.test_urls")
def test_unhandled_exception_returns_500_without_leaking_details(client: Client) -> None:
    response = client.get("/api/v1/_test/boom")

    assert response.status_code == 500
    body = response.json()
    assert body["error"]["code"] == "INTERNAL_ERROR"
    assert body["error"]["details"] == {}
    assert "super-internal-db-secret-detail" not in response.content.decode()
    assert "Traceback" not in response.content.decode()
    assert body["error"]["trace_id"] == response["X-Request-ID"]


@override_settings(ROOT_URLCONF="apps.common.tests.test_urls")
@pytest.mark.parametrize(
    ("incoming", "expected_preserved"),
    [
        ("req-123_abc.456", True),
        ("unsafe header\r\ninjection", False),
        ("has spaces", False),
        ("x" * 200, False),
    ],
)
def test_request_id_propagation_and_sanitization(
    client: Client,
    incoming: str,
    expected_preserved: bool,
) -> None:
    response = client.get("/api/v1/does-not-exist", HTTP_X_REQUEST_ID=incoming)

    assert response.status_code == 404
    returned_id = response["X-Request-ID"]
    assert response.json()["error"]["trace_id"] == returned_id
    if expected_preserved:
        assert returned_id == incoming
    else:
        assert returned_id != incoming
        assert returned_id.startswith("tr_")
