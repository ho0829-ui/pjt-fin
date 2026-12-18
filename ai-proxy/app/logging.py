"""Structured JSON logging with trace_id and fixed AI call fields (no secrets/prompts)."""

from __future__ import annotations

import contextvars
import json
import logging
import secrets
import sys
from datetime import UTC, datetime
from typing import Any

REQUEST_ID_HEADER = "X-Request-ID"
MAX_REQUEST_ID_LEN = 128

trace_id_var: contextvars.ContextVar[str | None] = contextvars.ContextVar("trace_id", default=None)

QUIET_THIRD_PARTY_LOGGERS = ("httpx", "httpcore", "openai")

_FIXED_AI_FIELDS = (
    "route",
    "result",
    "tokens_in",
    "tokens_out",
    "latency_ms",
    "first_token_ms",
    "ai_mode",
    "reasoning_tokens",
)


def generate_trace_id() -> str:
    return f"tr_{secrets.token_hex(16)}"


def sanitize_request_id(raw: str | None) -> str | None:
    if not raw:
        return None
    cleaned = raw.strip()
    if not cleaned or len(cleaned) > MAX_REQUEST_ID_LEN:
        return None
    if any(ord(ch) < 0x20 or ord(ch) > 0x7E for ch in cleaned):
        return None
    return cleaned


class JsonLogFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "timestamp": datetime.fromtimestamp(record.created, tz=UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
            "trace_id": getattr(record, "trace_id", None) or trace_id_var.get(),
        }
        for field in _FIXED_AI_FIELDS:
            if hasattr(record, field):
                payload[field] = getattr(record, field)
        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)
        return json.dumps(payload, ensure_ascii=False)


def configure_logging(level: str = "INFO") -> None:
    root = logging.getLogger()
    has_json = any(isinstance(h.formatter, JsonLogFormatter) for h in root.handlers)
    if not has_json:
        handler = logging.StreamHandler(sys.stdout)
        handler.setFormatter(JsonLogFormatter())
        kept = [h for h in root.handlers if type(h).__name__ == "LogCaptureHandler"]
        root.handlers = [handler, *kept]
    root.setLevel(level.upper())
    # Third-party HTTP/SDK loggers print request URLs (LLM_BASE_URL) at INFO and request bodies
    # (prompts, model names) at DEBUG; keep them at WARNING or above regardless of LOG_LEVEL.
    for name in QUIET_THIRD_PARTY_LOGGERS:
        logging.getLogger(name).setLevel(max(logging.WARNING, root.level))


def log_ai_call(
    logger: logging.Logger,
    *,
    route: str,
    result: str,
    tokens_in: int = 0,
    tokens_out: int = 0,
    latency_ms: int = 0,
    first_token_ms: int | None = None,
    ai_mode: str = "mock",
    reasoning_tokens: int = 0,
    level: int = logging.INFO,
) -> None:
    """Emit structured log entry with fixed fields required by D61 §1.10 (no prompt/body)."""
    logger.log(
        level,
        "ai-proxy %s result=%s",
        route,
        result,
        extra={
            "route": route,
            "result": result,
            "tokens_in": int(tokens_in),
            "tokens_out": int(tokens_out),
            "latency_ms": int(latency_ms),
            "first_token_ms": first_token_ms,
            "ai_mode": ai_mode,
            "reasoning_tokens": int(reasoning_tokens),
            "trace_id": trace_id_var.get(),
        },
    )
