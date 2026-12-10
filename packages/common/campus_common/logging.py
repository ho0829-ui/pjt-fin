import json
import logging
import sys
import time
from contextvars import ContextVar
from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

from starlette.types import ASGIApp, Message, Receive, Scope, Send

TRACE_ID_HEADER = "X-Trace-Id"
_MAX_TRACE_ID_LEN = 128
_STRUCTURED_EXTRA_FIELDS = ("method", "path", "status_code", "latency_ms")

trace_id_var: ContextVar[str] = ContextVar("trace_id", default="")
request_logger = logging.getLogger("campus_common.request")


def generate_trace_id() -> str:
    return f"tr_{uuid4().hex}"


def get_trace_id() -> str:
    return trace_id_var.get() or ""


class JsonLogFormatter(logging.Formatter):
    """Structured JSON formatter that always includes trace_id."""

    def __init__(self, service_name: str) -> None:
        super().__init__()
        self._service_name = service_name

    def format(self, record: logging.LogRecord) -> str:
        trace_id = getattr(record, "trace_id", None) or trace_id_var.get() or None
        payload: dict[str, Any] = {
            "timestamp": datetime.fromtimestamp(record.created, tz=UTC).isoformat(),
            "level": record.levelname,
            "service": self._service_name,
            "logger": record.name,
            "message": record.getMessage(),
            "trace_id": trace_id,
        }
        for field in _STRUCTURED_EXTRA_FIELDS:
            value = getattr(record, field, None)
            if value is not None:
                payload[field] = value
        if record.exc_info:
            payload["exc_info"] = self.formatException(record.exc_info)
        return json.dumps(payload, ensure_ascii=False)


def configure_logging(service_name: str, *, level: int = logging.INFO) -> None:
    """Configure JSON logging on the root logger and align Uvicorn loggers."""
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonLogFormatter(service_name=service_name))
    root = logging.getLogger()
    root.handlers.clear()
    root.addHandler(handler)
    root.setLevel(level)

    # Route uvicorn server/error logs through the JSON root handler, and silence
    # uvicorn's plain-text access logger (TraceIdMiddleware emits structured JSON access logs).
    for name in ("uvicorn", "uvicorn.error"):
        uv_logger = logging.getLogger(name)
        uv_logger.handlers.clear()
        uv_logger.propagate = True

    uv_access = logging.getLogger("uvicorn.access")
    uv_access.handlers.clear()
    uv_access.propagate = False


class TraceIdMiddleware:
    """Pure ASGI middleware that propagates X-Trace-Id and logs requests as JSON."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        incoming: str | None = None
        for raw_key, raw_val in scope.get("headers", ()):
            if raw_key.lower() == b"x-trace-id":
                candidate = raw_val.decode("latin-1").strip()
                if candidate and len(candidate) <= _MAX_TRACE_ID_LEN:
                    incoming = candidate
                break

        trace_id = incoming or generate_trace_id()
        scope.setdefault("state", {})["trace_id"] = trace_id
        token = trace_id_var.set(trace_id)
        start = time.perf_counter()
        status_code: int | None = None
        completed = False

        async def send_with_trace_id(message: Message) -> None:
            nonlocal status_code
            if message["type"] == "http.response.start":
                status_code = int(message["status"])
                headers = list(message.get("headers", ()))
                has_header = any(k.lower() == b"x-trace-id" for k, _ in headers)
                if not has_header:
                    headers.append((b"x-trace-id", trace_id.encode("latin-1")))
                    message = {**message, "headers": headers}
            await send(message)

        try:
            await self.app(scope, receive, send_with_trace_id)
            completed = True
        finally:
            latency_ms = max(0, round((time.perf_counter() - start) * 1000))
            logged_status = (
                status_code if status_code is not None else (500 if not completed else 0)
            )
            request_logger.info(
                "HTTP request",
                extra={
                    "trace_id": trace_id,
                    "method": scope.get("method", ""),
                    "path": scope.get("path", ""),
                    "status_code": logged_status,
                    "latency_ms": latency_ms,
                },
            )
            trace_id_var.reset(token)
