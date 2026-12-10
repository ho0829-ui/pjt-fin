import io
import json
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from pydantic import BaseModel

from campus_common import AppError, ErrorCode, create_app
from campus_common.logging import JsonLogFormatter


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

    @app.get("/sample/v1/app-rate-limited")
    async def app_rate_limited() -> None:
        raise AppError(
            ErrorCode.RATE_LIMITED,
            429,
            "요청이 너무 많아요.",
            headers={"Retry-After": "30", "X-RateLimit-Remaining": "0"},
        )

    @app.get("/sample/v1/http-500")
    async def http_500() -> None:
        raise HTTPException(status_code=500, detail="sensitive-db-secret")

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

    r405 = client.delete("/sample/v1/health")
    assert r405.status_code == 405
    assert r405.json()["error"]["code"] == "VALIDATION_FAILED"
    assert "GET" in r405.headers.get("allow", "")

    r429 = client.get("/sample/v1/rate-limited")
    assert r429.status_code == 429
    assert r429.json()["error"]["code"] == "RATE_LIMITED"
    assert r429.headers.get("retry-after") == "60"
    assert r429.headers.get("x-ratelimit-remaining") == "0"

    r429_app = client.get("/sample/v1/app-rate-limited", headers={"X-Trace-Id": "tr-rl-app"})
    assert r429_app.status_code == 429
    assert r429_app.json()["error"]["code"] == "RATE_LIMITED"
    assert r429_app.headers.get("retry-after") == "30"
    assert r429_app.headers.get("x-ratelimit-remaining") == "0"
    assert r429_app.headers.get("x-trace-id") == "tr-rl-app"

    r500_http = client.get("/sample/v1/http-500")
    assert r500_http.status_code == 500
    assert r500_http.json()["error"]["code"] == "INTERNAL_ERROR"
    assert "sensitive-db-secret" not in r500_http.text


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


def test_request_access_log_is_json_with_trace_id() -> None:
    app = _build_test_app()
    stream = io.StringIO()
    handler = logging.StreamHandler(stream)
    handler.setFormatter(JsonLogFormatter("sample"))
    req_logger = logging.getLogger("campus_common.request")
    req_logger.addHandler(handler)
    try:
        client = TestClient(app)
        res = client.get("/sample/v1/health", headers={"X-Trace-Id": "tr-access-1"})
        assert res.status_code == 200
    finally:
        req_logger.removeHandler(handler)

    lines = [line for line in stream.getvalue().splitlines() if line.strip()]
    assert len(lines) == 1
    parsed = json.loads(lines[0])
    assert parsed["trace_id"] == "tr-access-1"
    assert parsed["method"] == "GET"
    assert parsed["path"] == "/sample/v1/health"
    assert parsed["status_code"] == 200
    assert isinstance(parsed["latency_ms"], int)


def test_create_app_lifespan_runs_hook_and_cleans_resources(monkeypatch) -> None:
    events: list[str] = []

    async def fake_dispose() -> None:
        events.append("dispose_engine")

    async def fake_close_redis() -> None:
        events.append("close_redis")

    @asynccontextmanager
    async def custom_lifespan(_app: FastAPI) -> AsyncIterator[None]:
        events.append("enter")
        yield
        events.append("exit")

    monkeypatch.setattr("campus_common.app.dispose_engine", fake_dispose)
    monkeypatch.setattr("campus_common.app.close_redis", fake_close_redis)

    app = create_app("life", health_path="/health", lifespan=custom_lifespan)
    with TestClient(app) as client:
        assert client.get("/health").status_code == 200
        assert events == ["enter"]

    assert events == ["enter", "exit", "dispose_engine", "close_redis"]
