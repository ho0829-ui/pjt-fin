import io
import json
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from pydantic import BaseModel

import campus_common.app as common_app_module
from campus_common import AppError, ErrorCode, configure_logging, create_app
from campus_common.logging import ACCESS_LOGGER_NAME, JsonLogFormatter


class _ItemPayload(BaseModel):
    count: int


def _build_test_app():
    app = create_app("sample", health_path="/sample/v1/health")

    @app.post("/sample/v1/items")
    async def create_item(body: _ItemPayload) -> dict[str, int]:
        return {"count": body.count}

    @app.get("/sample/v1/domain-error")
    async def domain_error() -> None:
        raise AppError(
            ErrorCode.INVALID_STATE,
            409,
            "이미 종료된 회차예요.",
            details={"event_id": 42},
        )

    @app.get("/sample/v1/rate-limited")
    async def rate_limited() -> None:
        raise HTTPException(
            status_code=429,
            detail="too many requests",
            headers={"Retry-After": "60", "X-RateLimit-Remaining": "0"},
        )

    @app.get("/sample/v1/app-error-headers")
    async def app_error_headers() -> None:
        raise AppError(
            ErrorCode.RATE_LIMITED,
            429,
            "요청이 너무 많아요.",
            details={"window_sec": 60},
            headers={"Retry-After": "120", "X-RateLimit-Remaining": "0"},
        )

    @app.get("/sample/v1/http-500")
    async def http_500() -> None:
        raise HTTPException(status_code=500, detail="secret")

    @app.get("/sample/v1/boom")
    async def boom() -> None:
        raise RuntimeError("super-secret-internal-password-leak")

    return app


def test_trace_id_generated_and_propagated() -> None:
    app = _build_test_app()
    client = TestClient(app)

    res = client.get("/sample/v1/health")
    assert res.status_code == 200
    assert res.json() == {"data": {"status": "ok", "service": "sample"}}
    assert res.headers["X-Trace-Id"].startswith("tr_")

    custom_res = client.get("/sample/v1/health", headers={"X-Trace-Id": "custom-trace-123"})
    assert custom_res.status_code == 200
    assert custom_res.headers["X-Trace-Id"] == "custom-trace-123"


def test_validation_error_returns_400_with_details() -> None:
    client = TestClient(_build_test_app())
    res = client.post(
        "/sample/v1/items",
        json={"count": "not-an-int"},
        headers={"X-Trace-Id": "tr-val-400"},
    )
    assert res.status_code == 400
    assert res.headers["X-Trace-Id"] == "tr-val-400"
    body = res.json()
    assert body["error"]["code"] == "VALIDATION_FAILED"
    assert body["error"]["trace_id"] == "tr-val-400"
    assert len(body["error"]["details"]["errors"]) == 1
    assert body["error"]["details"]["errors"][0]["loc"] == ["body", "count"]


def test_not_found_and_method_not_allowed_and_429() -> None:
    client = TestClient(_build_test_app())

    r404 = client.get("/sample/v1/missing", headers={"X-Trace-Id": "tr-404"})
    assert r404.status_code == 404
    assert r404.headers["X-Trace-Id"] == "tr-404"
    assert r404.json()["error"]["code"] == "NOT_FOUND"
    assert r404.json()["error"]["trace_id"] == "tr-404"

    r405 = client.delete("/sample/v1/health", headers={"X-Trace-Id": "tr-405"})
    assert r405.status_code == 405
    assert r405.headers["X-Trace-Id"] == "tr-405"
    assert "GET" in r405.headers["Allow"]
    assert r405.json()["error"]["code"] == "VALIDATION_FAILED"

    r429 = client.get("/sample/v1/rate-limited", headers={"X-Trace-Id": "tr-429"})
    assert r429.status_code == 429
    assert r429.headers["X-Trace-Id"] == "tr-429"
    assert r429.headers["Retry-After"] == "60"
    assert r429.headers["X-RateLimit-Remaining"] == "0"
    assert r429.json()["error"]["code"] == "RATE_LIMITED"

    r_app_429 = client.get("/sample/v1/app-error-headers", headers={"X-Trace-Id": "tr-app-429"})
    assert r_app_429.status_code == 429
    assert r_app_429.headers["X-Trace-Id"] == "tr-app-429"
    assert r_app_429.headers["Retry-After"] == "120"
    assert r_app_429.headers["X-RateLimit-Remaining"] == "0"
    assert r_app_429.json()["error"]["code"] == "RATE_LIMITED"
    assert r_app_429.json()["error"]["details"] == {"window_sec": 60}


def test_http_exception_500_hides_detail() -> None:
    client = TestClient(_build_test_app())
    res = client.get("/sample/v1/http-500", headers={"X-Trace-Id": "tr-http-500"})
    assert res.status_code == 500
    assert res.headers["X-Trace-Id"] == "tr-http-500"
    assert res.json()["error"]["code"] == "INTERNAL_ERROR"
    assert "secret" not in res.text


def test_app_error_preserves_code_and_details() -> None:
    client = TestClient(_build_test_app())
    res = client.get("/sample/v1/domain-error", headers={"X-Trace-Id": "tr-409"})
    assert res.status_code == 409
    assert res.json() == {
        "error": {
            "code": "INVALID_STATE",
            "message": "이미 종료된 회차예요.",
            "details": {"event_id": 42},
            "trace_id": "tr-409",
        }
    }


def test_unhandled_500_hides_internals_and_logs_json_trace_id() -> None:
    app = _build_test_app()
    stream = io.StringIO()
    handler = logging.StreamHandler(stream)
    handler.setFormatter(JsonLogFormatter("sample"))
    err_logger = logging.getLogger("campus_common.errors")
    err_logger.addHandler(handler)
    try:
        client = TestClient(app, raise_server_exceptions=False)
        res = client.get("/sample/v1/boom", headers={"X-Trace-Id": "tr-500-check"})
    finally:
        err_logger.removeHandler(handler)

    assert res.status_code == 500
    assert res.headers["X-Trace-Id"] == "tr-500-check"
    body = res.json()
    assert body["error"]["code"] == "INTERNAL_ERROR"
    assert body["error"]["details"] == {}
    assert body["error"]["trace_id"] == "tr-500-check"
    assert "super-secret-internal-password-leak" not in res.text
    assert "Traceback" not in res.text

    log_lines = [line for line in stream.getvalue().splitlines() if line.strip()]
    assert len(log_lines) == 1
    parsed = json.loads(log_lines[0])
    assert parsed["trace_id"] == "tr-500-check"
    assert parsed["service"] == "sample"
    assert parsed["level"] == "ERROR"


def test_lifespan_disposes_engine_and_closes_redis_with_inner_service_lifespan(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    events: list[str] = []

    async def fake_dispose_engine() -> None:
        events.append("dispose_engine")

    async def fake_close_redis() -> None:
        events.append("close_redis")

    monkeypatch.setattr(common_app_module, "dispose_engine", fake_dispose_engine)
    monkeypatch.setattr(common_app_module, "close_redis", fake_close_redis)

    # 1. Default lifespan (no custom lifespan provided)
    default_app = create_app("default-life", health_path="/health")
    with TestClient(default_app) as client:
        assert client.get("/health").status_code == 200
        assert events == []
    assert events == ["dispose_engine", "close_redis"]

    # 2. Custom service lifespan runs inside the default cleanup
    events.clear()

    @asynccontextmanager
    async def service_lifespan(_app: FastAPI) -> AsyncIterator[None]:
        events.append("service_start")
        try:
            yield
        finally:
            events.append("service_stop")

    composed_app = create_app("custom-life", health_path="/health", lifespan=service_lifespan)
    with TestClient(composed_app) as client:
        assert client.get("/health").status_code == 200
        assert events == ["service_start"]
    assert events == ["service_start", "service_stop", "dispose_engine", "close_redis"]


def test_access_logging_emits_single_json_line_and_unifies_uvicorn() -> None:
    app = _build_test_app()

    # Uvicorn loggers are unified to root JSON handler; uvicorn.access is disabled
    for name in ("uvicorn", "uvicorn.error"):
        uv = logging.getLogger(name)
        assert uv.handlers == []
        assert uv.propagate is True
    uv_access = logging.getLogger("uvicorn.access")
    assert uv_access.handlers == []
    assert uv_access.propagate is False
    assert uv_access.disabled is True

    # Capture JSON access log on root handler level INFO
    stream = io.StringIO()
    handler = logging.StreamHandler(stream)
    handler.setFormatter(JsonLogFormatter("sample"))
    access_logger = logging.getLogger(ACCESS_LOGGER_NAME)
    access_logger.setLevel(logging.INFO)
    access_logger.addHandler(handler)
    try:
        client = TestClient(app)
        res = client.post(
            "/sample/v1/items",
            json={"count": 3},
            headers={"X-Trace-Id": "tr-access-1"},
        )
        assert res.status_code == 200

        # Health path is logged at DEBUG, so not emitted at INFO level
        health_res = client.get("/sample/v1/health", headers={"X-Trace-Id": "tr-health-1"})
        assert health_res.status_code == 200

        info_lines = [line for line in stream.getvalue().splitlines() if line.strip()]
        assert len(info_lines) == 1
        parsed = json.loads(info_lines[0])
        assert parsed["trace_id"] == "tr-access-1"
        assert parsed["method"] == "POST"
        assert parsed["path"] == "/sample/v1/items"
        assert parsed["status"] == 200
        assert isinstance(parsed["latency_ms"], int | float)
        assert parsed["latency_ms"] >= 0
        assert parsed["level"] == "INFO"

        # When DEBUG is enabled, health path is logged at DEBUG with trace_id
        stream.truncate(0)
        stream.seek(0)
        access_logger.setLevel(logging.DEBUG)
        client.get("/sample/v1/health", headers={"X-Trace-Id": "tr-health-debug"})
        debug_lines = [line for line in stream.getvalue().splitlines() if line.strip()]
        assert len(debug_lines) == 1
        parsed_health = json.loads(debug_lines[0])
        assert parsed_health["level"] == "DEBUG"
        assert parsed_health["path"] == "/sample/v1/health"
        assert parsed_health["status"] == 200
        assert parsed_health["trace_id"] == "tr-health-debug"
    finally:
        access_logger.removeHandler(handler)
        access_logger.setLevel(logging.NOTSET)
        configure_logging("sample")
