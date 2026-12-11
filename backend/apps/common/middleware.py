from __future__ import annotations

import logging
import time
from collections.abc import Callable

from django.http import HttpRequest, HttpResponse

from apps.common.logging import REQUEST_ID_HEADER, normalize_request_id, trace_id_var

access_logger = logging.getLogger("apps.common.access")

_HEALTH_PATHS = frozenset({"/api/v1/health", "/api/v1/health/ready"})


class TraceIdMiddleware:
    """Assign and propagate X-Request-ID / trace_id and emit structured access logs."""

    def __init__(self, get_response: Callable[[HttpRequest], HttpResponse]) -> None:
        self.get_response = get_response

    def __call__(self, request: HttpRequest) -> HttpResponse:
        trace_id = normalize_request_id(request.META.get("HTTP_X_REQUEST_ID"))
        request.trace_id = trace_id  # type: ignore[attr-defined]
        token = trace_id_var.set(trace_id)
        start = time.perf_counter()
        status_code = 500
        try:
            response = self.get_response(request)
            status_code = response.status_code
            response[REQUEST_ID_HEADER] = trace_id
            return response
        finally:
            latency_ms = round((time.perf_counter() - start) * 1000, 2)
            path = request.path
            log_level = logging.DEBUG if path in _HEALTH_PATHS else logging.INFO
            access_logger.log(
                log_level,
                "%s %s %s",
                request.method,
                path,
                status_code,
                extra={
                    "method": request.method,
                    "path": path,
                    "status": status_code,
                    "latency_ms": latency_ms,
                    "trace_id": trace_id,
                },
            )
            trace_id_var.reset(token)
