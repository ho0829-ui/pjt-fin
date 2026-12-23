from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Callable
from typing import Any

from asgiref.sync import iscoroutinefunction, markcoroutinefunction
from django.http import HttpRequest, HttpResponse, JsonResponse

from apps.common.exceptions import ErrorCode, build_error_payload
from apps.common.logging import (
    REQUEST_ID_HEADER,
    client_request_id_var,
    extract_client_request_id,
    generate_trace_id,
    resolve_trace_id,
    trace_id_var,
)
from apps.common.metrics import CLIENT_CLOSED_STATUS, HEALTH_PATHS, record_http
from apps.common.ws.state import is_draining

access_logger = logging.getLogger("apps.common.access")

_HEALTH_PATHS = HEALTH_PATHS


class TraceIdMiddleware:
    """Assign a server-generated trace_id (X-Request-ID) and emit structured access logs.

    Supports both WSGI (sync) and ASGI (async) request chains.
    """

    sync_capable = True
    async_capable = True

    def __init__(self, get_response: Callable[[HttpRequest], Any]) -> None:
        self.get_response = get_response
        self._is_async = iscoroutinefunction(get_response)
        if self._is_async:
            markcoroutinefunction(self)

    def _prepare(self, request: HttpRequest) -> tuple[str, str | None, Any, Any, float]:
        trace_id = generate_trace_id()
        client_request_id = extract_client_request_id(request.META.get("HTTP_X_REQUEST_ID"))
        request.trace_id = trace_id  # type: ignore[attr-defined]
        request.client_request_id = client_request_id  # type: ignore[attr-defined]
        trace_token = trace_id_var.set(trace_id)
        client_token = client_request_id_var.set(client_request_id or "")
        return trace_id, client_request_id, trace_token, client_token, time.perf_counter()

    def _finish(
        self,
        request: HttpRequest,
        *,
        trace_id: str,
        client_request_id: str | None,
        status_code: int,
        start: float,
        trace_token: Any,
        client_token: Any,
    ) -> None:
        latency_ms = round((time.perf_counter() - start) * 1000, 2)
        path = request.path
        log_level = logging.DEBUG if path in _HEALTH_PATHS else logging.INFO
        extra: dict[str, Any] = {
            "method": request.method,
            "path": path,
            "status": status_code,
            "latency_ms": latency_ms,
            "trace_id": trace_id,
        }
        if client_request_id:
            extra["client_request_id"] = client_request_id
        access_logger.log(
            log_level,
            "%s %s %s",
            request.method,
            path,
            status_code,
            extra=extra,
        )
        trace_id_var.reset(trace_token)
        client_request_id_var.reset(client_token)

    def __call__(self, request: HttpRequest) -> Any:
        if self._is_async:
            return self._acall(request)
        trace_id, client_request_id, trace_token, client_token, start = self._prepare(request)
        status_code = 500
        try:
            response: HttpResponse = self.get_response(request)
            status_code = response.status_code
            response[REQUEST_ID_HEADER] = trace_id
            return response
        except asyncio.CancelledError:
            # The client closed the connection (or the server is shutting down) before a
            # response existed. View and DB errors never land here: Django has already
            # turned them into a 500 response inside get_response.
            status_code = CLIENT_CLOSED_STATUS
            raise
        finally:
            self._finish(
                request,
                trace_id=trace_id,
                client_request_id=client_request_id,
                status_code=status_code,
                start=start,
                trace_token=trace_token,
                client_token=client_token,
            )
            record_http(request.path, status_code, (time.perf_counter() - start) * 1000)

    async def _acall(self, request: HttpRequest) -> HttpResponse:
        trace_id, client_request_id, trace_token, client_token, start = self._prepare(request)
        status_code = 500
        try:
            response: HttpResponse = await self.get_response(request)
            status_code = response.status_code
            response[REQUEST_ID_HEADER] = trace_id
            return response
        except asyncio.CancelledError:
            # Same as the sync chain: cancelled before a response existed.
            status_code = CLIENT_CLOSED_STATUS
            raise
        finally:
            self._finish(
                request,
                trace_id=trace_id,
                client_request_id=client_request_id,
                status_code=status_code,
                start=start,
                trace_token=trace_token,
                client_token=client_token,
            )


class HealthShortCircuitMiddleware:
    """Short-circuit non-browser liveness probes before ALLOWED_HOSTS / SSL redirect."""

    sync_capable = True
    async_capable = True

    def __init__(self, get_response: Callable[[HttpRequest], Any]) -> None:
        self.get_response = get_response
        self._is_async = iscoroutinefunction(get_response)
        if self._is_async:
            markcoroutinefunction(self)

    @staticmethod
    def _should_short_circuit(request: HttpRequest) -> bool:
        return (
            request.path == "/api/v1/health"
            and request.method in {"GET", "HEAD"}
            and not request.META.get("HTTP_ORIGIN")
        )

    @staticmethod
    def _build_health_response(request: HttpRequest) -> HttpResponse:
        if is_draining():
            if request.method == "HEAD":
                response: HttpResponse = HttpResponse(status=503, content_type="application/json")
            else:
                trace_id = resolve_trace_id(request)
                response = JsonResponse(
                    build_error_payload(
                        code=ErrorCode.SERVICE_UNAVAILABLE,
                        message="서버가 종료 중이에요.",
                        details={"draining": True},
                        trace_id=trace_id,
                    ),
                    status=503,
                    json_dumps_params={"ensure_ascii": False},
                )
            # Suppress Django's django.request ERROR log for expected draining 503 responses.
            response._has_been_logged = True  # type: ignore[attr-defined]
            return response
        if request.method == "HEAD":
            return HttpResponse(status=200, content_type="application/json")
        return JsonResponse({"data": {"status": "ok"}, "meta": {}}, status=200)

    def __call__(self, request: HttpRequest) -> Any:
        if self._is_async:
            return self._acall(request)
        if self._should_short_circuit(request):
            return self._build_health_response(request)
        return self.get_response(request)

    async def _acall(self, request: HttpRequest) -> HttpResponse:
        if self._should_short_circuit(request):
            return self._build_health_response(request)
        return await self.get_response(request)


class WebSocketAccessLogMiddleware:
    """Log WebSocket connections using path only (never query string tokens)."""

    def __init__(self, inner: Any) -> None:
        self.inner = inner

    async def __call__(self, scope: dict[str, Any], receive: Any, send: Any) -> Any:
        if scope.get("type") != "websocket":
            return await self.inner(scope, receive, send)

        trace_id = generate_trace_id()
        raw_client_id: str | None = None
        for key, value in scope.get("headers", ()):
            if key.lower() == b"x-request-id":
                raw_client_id = value.decode("latin-1", errors="ignore")
                break
        client_request_id = extract_client_request_id(raw_client_id)

        scope["trace_id"] = trace_id
        scope["client_request_id"] = client_request_id
        trace_token = trace_id_var.set(trace_id)
        client_token = client_request_id_var.set(client_request_id or "")
        start = time.perf_counter()
        ws_status = "rejected"

        async def wrapped_send(message: dict[str, Any]) -> None:
            nonlocal ws_status
            msg_type = message.get("type")
            if msg_type == "websocket.accept":
                ws_status = "accepted"
            elif msg_type == "websocket.close" and ws_status == "rejected":
                ws_status = f"closed:{message.get('code', 1000)}"
            await send(message)

        try:
            return await self.inner(scope, receive, wrapped_send)
        finally:
            latency_ms = round((time.perf_counter() - start) * 1000, 2)
            path = str(scope.get("path", ""))
            extra: dict[str, Any] = {
                "method": "WS",
                "path": path,
                "status": ws_status,
                "latency_ms": latency_ms,
                "trace_id": trace_id,
            }
            if client_request_id:
                extra["client_request_id"] = client_request_id
            log_level = logging.DEBUG if path == "/ws/health/" else logging.INFO
            access_logger.log(log_level, "WS %s %s", path, ws_status, extra=extra)
            trace_id_var.reset(trace_token)
            client_request_id_var.reset(client_token)
