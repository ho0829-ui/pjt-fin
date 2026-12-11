from __future__ import annotations

import base64
import io
import json
import logging
import secrets
from pathlib import Path

import pytest
import yaml
from django.conf import settings
from django.core.management import call_command
from django.test import AsyncClient, Client, override_settings
from drf_spectacular.generators import SchemaGenerator

from apps.accounts.models import User
from apps.common.logging import JsonLogFormatter, redact_emails


@override_settings(ROOT_URLCONF="apps.common.tests.test_urls")
def test_success_response_is_wrapped_in_envelope(client: Client) -> None:
    response = client.get("/api/v1/_test/sample")

    assert response.status_code == 200
    assert response.json() == {"data": {"hello": "world"}, "meta": {}}
    assert response["X-Request-ID"].startswith("tr_")


@override_settings(ROOT_URLCONF="apps.common.tests.test_urls")
def test_resource_with_data_and_meta_keys_is_still_wrapped(client: Client) -> None:
    response = client.get("/api/v1/_test/data-meta")

    assert response.status_code == 200
    assert response.json() == {
        "data": {"data": [1, 2], "meta": "user-meta"},
        "meta": {},
    }


@override_settings(ROOT_URLCONF="apps.common.tests.test_urls")
def test_explicit_envelope_helper_passes_through_without_double_wrapping(client: Client) -> None:
    response = client.get("/api/v1/_test/explicit-envelope")

    assert response.status_code == 200
    assert response.json() == {"data": {"ok": True}, "meta": {"extra": "value"}}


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
def test_csrf_enforced_post_to_missing_api_route_returns_404_json() -> None:
    csrf_client = Client(enforce_csrf_checks=True)
    response = csrf_client.post(
        "/api/v1/does-not-exist",
        data=json.dumps({"hello": "world"}),
        content_type="application/json",
    )

    assert response.status_code == 404
    assert response["Content-Type"].startswith("application/json")
    assert response.json()["error"]["code"] == "NOT_FOUND"


@override_settings(ROOT_URLCONF="apps.common.tests.test_urls")
def test_csrf_failure_on_api_path_returns_403_json() -> None:
    csrf_client = Client(enforce_csrf_checks=True)
    response = csrf_client.post("/api/v1/_test/csrf-protected")

    assert response.status_code == 403
    assert response["Content-Type"].startswith("application/json")
    body = response.json()
    assert body["error"]["code"] == "FORBIDDEN"
    assert body["error"]["trace_id"] == response["X-Request-ID"]


@override_settings(ROOT_URLCONF="apps.common.tests.test_urls", ALLOWED_HOSTS=["testserver"])
def test_disallowed_host_on_api_path_returns_400_json(client: Client) -> None:
    response = client.get("/api/v1/_test/sample", HTTP_HOST="evil.example.com")

    assert response.status_code == 400
    assert response["Content-Type"].startswith("application/json")
    body = response.json()
    assert body["error"]["code"] == "VALIDATION_FAILED"
    assert body["error"]["trace_id"]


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
def test_malformed_json_body_returns_400_validation_failed(client: Client) -> None:
    response = client.post(
        "/api/v1/_test/sample",
        data="{invalid-json",
        content_type="application/json",
    )

    assert response.status_code == 400
    assert response.json()["error"]["code"] == "VALIDATION_FAILED"


@override_settings(ROOT_URLCONF="apps.common.tests.test_urls")
def test_unsupported_media_type_returns_415_validation_failed(client: Client) -> None:
    response = client.post(
        "/api/v1/_test/sample",
        data="<xml/>",
        content_type="application/xml",
    )

    assert response.status_code == 415
    assert response.json()["error"]["code"] == "VALIDATION_FAILED"


@override_settings(ROOT_URLCONF="apps.common.tests.test_urls")
def test_http404_inside_drf_view_returns_404_not_found(client: Client) -> None:
    response = client.get("/api/v1/_test/http404")

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "NOT_FOUND"


@override_settings(ROOT_URLCONF="apps.common.tests.test_urls")
def test_401_not_authenticated_and_custom_expired_token_code(client: Client) -> None:
    r1 = client.get("/api/v1/_test/not-auth")
    assert r1.status_code == 401
    assert r1["WWW-Authenticate"] == "Bearer"
    assert r1.json()["error"]["code"] == "AUTH_REQUIRED"

    r2 = client.get("/api/v1/_test/expired-token")
    assert r2.status_code == 401
    assert r2["WWW-Authenticate"] == "Bearer"
    assert r2.json()["error"]["code"] == "AUTH_TOKEN_EXPIRED"


@override_settings(ROOT_URLCONF="apps.common.tests.test_urls")
def test_403_permission_denied_returns_forbidden(client: Client) -> None:
    response = client.get("/api/v1/_test/forbidden")

    assert response.status_code == 403
    assert response.json()["error"]["code"] == "FORBIDDEN"


@pytest.mark.django_db
@override_settings(ROOT_URLCONF="apps.common.tests.test_urls")
def test_basic_auth_header_is_ignored_by_default(client: Client) -> None:
    raw_password = secrets.token_urlsafe(16)
    User.objects.create_user(
        email="basic@example.com",
        password=raw_password,
        nickname="basicuser",
    )
    token = base64.b64encode(f"basic@example.com:{raw_password}".encode()).decode()

    response = client.get(
        "/api/v1/_test/auth-required",
        HTTP_AUTHORIZATION=f"Basic {token}",
    )

    assert response.status_code == 401
    assert response["WWW-Authenticate"] == "Bearer"
    assert response.json()["error"]["code"] == "AUTH_REQUIRED"


@pytest.mark.django_db
@override_settings(ROOT_URLCONF="apps.common.tests.test_urls")
def test_unauthenticated_and_session_login_both_return_401_auth_required(client: Client) -> None:
    anon_resp = client.get("/api/v1/_test/auth-required")
    assert anon_resp.status_code == 401
    assert anon_resp["WWW-Authenticate"] == "Bearer"
    assert anon_resp.json()["error"]["code"] == "AUTH_REQUIRED"

    user = User.objects.create_user(
        email="session@example.com",
        password=secrets.token_urlsafe(16),
        nickname="sessuser",
    )
    client.force_login(user)

    sess_resp = client.get("/api/v1/_test/auth-required")
    assert sess_resp.status_code == 401
    assert sess_resp["WWW-Authenticate"] == "Bearer"
    assert sess_resp.json()["error"]["code"] == "AUTH_REQUIRED"


@override_settings(
    ROOT_URLCONF="apps.common.tests.test_urls",
    DATA_UPLOAD_MAX_MEMORY_SIZE=512,
)
def test_request_data_too_big_and_suspicious_operation_return_400_without_error_log(
    client: Client,
    caplog: pytest.LogCaptureFixture,
) -> None:
    oversized_body = json.dumps({"title": "a" * 1024, "count": 1})
    with caplog.at_level(logging.WARNING):
        big_resp = client.post(
            "/api/v1/_test/sample",
            data=oversized_body,
            content_type="application/json",
        )
        suspicious_resp = client.get("/api/v1/_test/suspicious")

    assert big_resp.status_code == 400
    assert big_resp.json()["error"]["code"] == "VALIDATION_FAILED"
    assert suspicious_resp.status_code == 400
    assert suspicious_resp.json()["error"]["code"] == "VALIDATION_FAILED"
    error_records = [rec for rec in caplog.records if rec.levelno >= logging.ERROR]
    assert error_records == []


@override_settings(
    ROOT_URLCONF="apps.common.tests.test_urls",
    DATA_UPLOAD_MAX_MEMORY_SIZE=512,
)
def test_plain_django_view_oversized_body_returns_400_without_error_or_traceback(
    client: Client,
    caplog: pytest.LogCaptureFixture,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sec_logger = logging.getLogger("django.security")
    assert sec_logger.handlers
    buf = io.StringIO()
    monkeypatch.setattr(sec_logger.handlers[0], "stream", buf)

    with caplog.at_level(logging.WARNING):
        response = client.post(
            "/api/v1/_test/plain-body",
            data={"blob": "x" * 2048},
        )

    assert response.status_code == 400
    assert response.json()["error"]["code"] == "VALIDATION_FAILED"
    error_records = [rec for rec in caplog.records if rec.levelno >= logging.ERROR]
    assert error_records == []

    sec_lines = [
        json.loads(line) for line in buf.getvalue().splitlines() if line.strip().startswith("{")
    ]
    assert sec_lines
    for row in sec_lines:
        assert row["logger"].startswith("django.security")
        assert row["level"] == "WARNING"
        assert "exc_info" not in row
        assert row["trace_id"] == response["X-Request-ID"]


def test_redact_emails_masks_real_emails_but_preserves_node_names_and_masked_urls() -> None:
    assert redact_emails("send failed for user@example.com") == "send failed for ***@***"
    assert redact_emails("send failed for someone@example.com.") == "send failed for ***@***."
    assert (
        redact_emails("GET /api/v1/users/someone@example.com 404")
        == "GET /api/v1/users/***@*** 404"
    )
    assert redact_emails("a.b@example.com.\nnext") == "***@***.\nnext"
    assert (
        redact_emails("Key (email)=(dup.person+1@sub.campus.ac.kr) already exists.")
        == "Key (email)=(***@***) already exists."
    )
    assert redact_emails("celery@worker1 ready.") == "celery@worker1 ready."
    assert redact_emails("probe-wt8@host.local ready.") == "probe-wt8@host.local ready."
    assert redact_emails("user@localhost") == "user@localhost"
    assert (
        redact_emails("Cannot connect to redis://:**@localhost:6379/0")
        == "Cannot connect to redis://:**@localhost:6379/0"
    )
    assert (
        redact_emails("Cannot connect to redis://:**@redis.example.com:6379/0")
        == "Cannot connect to redis://:**@redis.example.com:6379/0"
    )


@override_settings(ROOT_URLCONF="apps.common.tests.test_urls")
def test_conflict_exception_returns_409(client: Client) -> None:
    response = client.post("/api/v1/_test/conflict")

    assert response.status_code == 409
    body = response.json()
    assert body["error"]["code"] == "EMAIL_TAKEN"
    assert body["error"]["details"] == {"email": "duplicate"}
    assert body["error"]["trace_id"] == response["X-Request-ID"]


@override_settings(ROOT_URLCONF="apps.common.tests.test_urls")
def test_rate_limited_and_drf_throttled_return_429_with_retry_after(client: Client) -> None:
    r1 = client.get("/api/v1/_test/rate-limit")
    assert r1.status_code == 429
    assert r1["Retry-After"] == "45"
    assert r1.json()["error"]["code"] == "RATE_LIMITED"

    r2 = client.get("/api/v1/_test/drf-throttled")
    assert r2.status_code == 429
    assert r2["Retry-After"] == "13"
    assert r2.json()["error"]["code"] == "RATE_LIMITED"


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
def test_non_drf_handler500_returns_json_on_api_path() -> None:
    no_raise_client = Client(raise_request_exception=False)
    response = no_raise_client.get("/api/v1/_test/raw-500")

    assert response.status_code == 500
    assert response["Content-Type"].startswith("application/json")
    body = response.json()
    assert body["error"]["code"] == "INTERNAL_ERROR"
    assert "raw-django-500-secret" not in response.content.decode()
    assert body["error"]["trace_id"] == response["X-Request-ID"]


@override_settings(ROOT_URLCONF="apps.common.tests.test_urls")
def test_log_formatter_redacts_raw_email_and_preserves_request_trace_id(
    client: Client,
    caplog: pytest.LogCaptureFixture,
) -> None:
    formatter = JsonLogFormatter()
    with caplog.at_level(logging.ERROR):
        response = client.get("/api/v1/_test/email-boom")

    assert response.status_code == 500
    formatted_lines = [formatter.format(rec) for rec in caplog.records]
    assert formatted_lines
    for line in formatted_lines:
        assert "dup.person@example.com" not in line
        parsed = json.loads(line)
        assert parsed["trace_id"] == response["X-Request-ID"]
    assert any("***@***" in line for line in formatted_lines)


@override_settings(ROOT_URLCONF="apps.common.tests.test_urls")
@pytest.mark.parametrize(
    ("incoming", "expected_in_log"),
    [
        ("req-123_abc.456", "req-123_abc.456"),
        ("unsafe header\r\ninjection", None),
        ("has spaces", None),
        ("x" * 200, None),
    ],
)
def test_trace_id_is_always_server_generated_and_client_id_logged_separately(
    client: Client,
    caplog: pytest.LogCaptureFixture,
    incoming: str,
    expected_in_log: str | None,
) -> None:
    formatter = JsonLogFormatter()
    with caplog.at_level(logging.INFO, logger="apps.common.access"):
        response = client.get("/api/v1/does-not-exist", HTTP_X_REQUEST_ID=incoming)

    assert response.status_code == 404
    server_trace_id = response["X-Request-ID"]
    assert server_trace_id.startswith("tr_")
    assert server_trace_id != incoming
    assert response.json()["error"]["trace_id"] == server_trace_id

    access_records = [rec for rec in caplog.records if rec.name == "apps.common.access"]
    assert access_records
    parsed = json.loads(formatter.format(access_records[-1]))
    assert parsed["trace_id"] == server_trace_id
    assert parsed.get("client_request_id") == expected_in_log


def test_cors_allows_x_request_id_and_exposes_required_headers(client: Client) -> None:
    origin = settings.DOMAIN
    preflight = client.options(
        "/api/v1/health",
        HTTP_ORIGIN=origin,
        HTTP_ACCESS_CONTROL_REQUEST_METHOD="GET",
        HTTP_ACCESS_CONTROL_REQUEST_HEADERS="x-request-id",
    )
    assert preflight.status_code == 200
    allow_headers = preflight["Access-Control-Allow-Headers"].lower()
    assert "x-request-id" in allow_headers

    get_resp = client.get("/api/v1/health", HTTP_ORIGIN=origin)
    assert get_resp.status_code == 200
    expose_headers = {h.strip() for h in get_resp["Access-Control-Expose-Headers"].split(",")}
    assert {"X-Request-ID", "Retry-After", "X-RateLimit-Remaining"}.issubset(expose_headers)


def test_schema_endpoint_is_not_wrapped_in_envelope(client: Client) -> None:
    response = client.get("/api/schema/")

    assert response.status_code == 200
    text = response.content.decode()
    assert "openapi:" in text
    assert not text.lstrip().startswith('{"data":')


@override_settings(ROOT_URLCONF="apps.common.tests.test_urls")
def test_openapi_schema_reflects_envelope_domain_key_and_errors() -> None:
    generator = SchemaGenerator(urlconf="apps.common.tests.test_urls")
    schema = generator.get_schema(request=None, public=True)
    assert schema is not None

    health_op = schema["paths"]["/api/v1/health"]["get"]
    health_200 = health_op["responses"]["200"]["content"]["application/json"]["schema"]
    assert set(health_200["required"]) == {"data", "meta"}
    assert "4XX" in health_op["responses"]
    assert "5XX" in health_op["responses"]

    users_op = schema["paths"]["/api/v1/_test/users"]["get"]
    users_200_ref = users_op["responses"]["200"]["content"]["application/json"]["schema"]["$ref"]
    comp_name = users_200_ref.rsplit("/", 1)[-1]
    comp = schema["components"]["schemas"][comp_name]
    assert "users" in comp["properties"]["data"]["properties"]
    assert "items" not in comp["properties"]["data"]["properties"]


def test_spectacular_fail_on_warn_passes_with_default_bearer_auth_view(tmp_path: Path) -> None:
    schema_file = tmp_path / "schema.yml"
    call_command(
        "spectacular",
        urlconf="apps.common.tests.test_schema_urls",
        validate=True,
        fail_on_warn=True,
        file=str(schema_file),
    )

    schema = yaml.safe_load(schema_file.read_text(encoding="utf-8"))
    schemes = schema["components"]["securitySchemes"]
    assert schemes["BearerAuth"] == {
        "type": "http",
        "scheme": "bearer",
        "bearerFormat": "JWT",
    }
    users_op = schema["paths"]["/api/v1/_schema/users"]["get"]
    assert {"BearerAuth": []} in users_op["security"]


@pytest.mark.asyncio
@override_settings(ROOT_URLCONF="apps.common.tests.test_urls")
async def test_async_view_works_with_async_capable_middleware() -> None:
    async_client = AsyncClient()
    response = await async_client.get("/api/v1/_test/async")

    assert response.status_code == 200
    assert response.content == b"async-ok"
    assert response["X-Request-ID"].startswith("tr_")
