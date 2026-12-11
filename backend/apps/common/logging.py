from __future__ import annotations

import json
import logging
import re
from contextvars import ContextVar
from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

REQUEST_ID_HEADER = "X-Request-ID"
SAFE_REQUEST_ID_RE = re.compile(r"^[A-Za-z0-9._-]{1,128}$")
# Match real email addresses (local@domain.tld) while preserving Celery node names
# (name@host, name@host.local) and masked broker URLs (redis://:**@host:6379/0).
_EMAIL_RE = re.compile(
    r"(?<![A-Za-z0-9._%+\-])"
    r"[A-Za-z0-9._%+\-]+@(?:[A-Za-z0-9-]+\.)+(?!local\b)[A-Za-z]{2,}"
    r"(?![A-Za-z0-9-])"
)
_ACCESS_LOG_FIELDS = ("method", "path", "status", "latency_ms")

trace_id_var: ContextVar[str] = ContextVar("trace_id", default="")
client_request_id_var: ContextVar[str] = ContextVar("client_request_id", default="")


def generate_trace_id() -> str:
    return f"tr_{uuid4().hex}"


def get_trace_id() -> str:
    return trace_id_var.get() or ""


def extract_client_request_id(raw: str | None) -> str | None:
    """Return a validated client-supplied X-Request-ID for logging only, or None."""
    if isinstance(raw, str):
        candidate = raw.strip()
        if candidate and SAFE_REQUEST_ID_RE.fullmatch(candidate):
            return candidate
    return None


def redact_emails(text: str) -> str:
    """Mask raw email addresses so PII never appears in log output."""
    return _EMAIL_RE.sub("***@***", text)


def resolve_trace_id(request: Any | None = None) -> str:
    if request is not None:
        req_trace = getattr(request, "trace_id", None)
        if isinstance(req_trace, str) and req_trace:
            return req_trace
    return get_trace_id() or generate_trace_id()


class SecurityWarningFilter(logging.Filter):
    """Downgrade django.security errors (e.g. RequestDataTooBig) to WARNING without traceback."""

    def filter(self, record: logging.LogRecord) -> bool:
        if record.levelno >= logging.ERROR:
            record.levelno = logging.WARNING
            record.levelname = "WARNING"
        record.exc_info = None
        record.exc_text = None
        return True


class JsonLogFormatter(logging.Formatter):
    """Structured JSON log formatter that always includes trace_id and masks emails."""

    def __init__(self, *, include_exc_info: bool = True) -> None:
        super().__init__()
        self._include_exc_info = include_exc_info

    def format(self, record: logging.LogRecord) -> str:
        req = getattr(record, "request", None)
        trace_id = (
            getattr(record, "trace_id", None)
            or getattr(req, "trace_id", None)
            or trace_id_var.get()
            or None
        )
        client_request_id = (
            getattr(record, "client_request_id", None)
            or getattr(req, "client_request_id", None)
            or client_request_id_var.get()
            or None
        )
        payload: dict[str, Any] = {
            "timestamp": datetime.fromtimestamp(record.created, tz=UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": redact_emails(record.getMessage()),
            "trace_id": trace_id,
        }
        if client_request_id:
            payload["client_request_id"] = client_request_id
        for field in _ACCESS_LOG_FIELDS:
            if hasattr(record, field):
                payload[field] = getattr(record, field)
        if self._include_exc_info and record.exc_info:
            payload["exc_info"] = redact_emails(self.formatException(record.exc_info))
        return json.dumps(payload, ensure_ascii=False)
