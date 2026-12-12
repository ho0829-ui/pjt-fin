"""Outermost pure-ASGI request context: trace_id + X-Request-ID + unhandled-error boundary (L1).

Starlette's ``ServerErrorMiddleware`` re-raises after calling an ``Exception`` handler, and
uvicorn then prints the full traceback (including the exception message) to stderr outside the
JSON log formatter. This middleware sits inside it, catches every unhandled exception, logs only
the exception type with the request's trace_id, answers a standard 500 envelope (or ends an
already-started response) and does **not** re-raise. It is pure ASGI (no BaseHTTPMiddleware), so
``http.disconnect`` reaches streaming endpoints unchanged.
"""

from __future__ import annotations

import json
import logging

from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.errors import ErrorCode, build_error_payload
from app.logging import (
    REQUEST_ID_HEADER,
    generate_trace_id,
    sanitize_request_id,
    trace_id_var,
)

logger = logging.getLogger("app.main")

_REQUEST_ID_HEADER_BYTES = REQUEST_ID_HEADER.lower().encode("latin-1")


class RequestContextMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        incoming: str | None = None
        for name, value in scope.get("headers", []):
            if name == _REQUEST_ID_HEADER_BYTES:
                incoming = sanitize_request_id(value.decode("latin-1", errors="replace"))
                break
        trace_id = incoming or generate_trace_id()
        token = trace_id_var.set(trace_id)
        response_started = False
        response_finished = False

        async def send_with_request_id(message: Message) -> None:
            nonlocal response_started, response_finished
            if message["type"] == "http.response.start":
                response_started = True
                headers = [
                    (k, v) for k, v in message.get("headers", []) if k != _REQUEST_ID_HEADER_BYTES
                ]
                headers.append((_REQUEST_ID_HEADER_BYTES, trace_id.encode("latin-1")))
                message = {**message, "headers": headers}
            elif message["type"] == "http.response.body" and not message.get("more_body"):
                response_finished = True
            await send(message)

        try:
            await self.app(scope, receive, send_with_request_id)
        except Exception as exc:  # noqa: BLE001 - boundary: never re-raise to the server
            logger.error(
                "Unhandled ai-proxy exception (%s)",
                type(exc).__name__,
                extra={"trace_id": trace_id},
            )
            try:
                if not response_started:
                    body = json.dumps(
                        build_error_payload(
                            code=ErrorCode.INTERNAL_ERROR,
                            message="서버 내부 오류가 발생했어요.",
                            details={},
                            trace_id=trace_id,
                        ),
                        ensure_ascii=False,
                    ).encode("utf-8")
                    await send_with_request_id(
                        {
                            "type": "http.response.start",
                            "status": 500,
                            "headers": [
                                (b"content-type", b"application/json"),
                                (b"content-length", str(len(body)).encode("latin-1")),
                            ],
                        }
                    )
                    await send_with_request_id({"type": "http.response.body", "body": body})
                elif not response_finished:
                    await send_with_request_id({"type": "http.response.body", "body": b""})
            except OSError:
                pass  # client already gone
        finally:
            trace_id_var.reset(token)
