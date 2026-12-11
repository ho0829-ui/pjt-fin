from __future__ import annotations

from typing import Any

from django.http import HttpRequest, HttpResponse, JsonResponse
from django.views import defaults as django_defaults
from django.views.decorators.csrf import csrf_exempt
from drf_spectacular.utils import OpenApiResponse, extend_schema
from rest_framework import serializers
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.common import health as health_checks
from apps.common.exceptions import ErrorCode, ServiceUnavailable, build_error_payload
from apps.common.logging import REQUEST_ID_HEADER, resolve_trace_id
from apps.common.schema import ErrorEnvelopeSchemaSerializer
from apps.common.ws.state import is_draining


def _draining_health_response(request: Request) -> Response:
    trace_id = resolve_trace_id(request)
    response = Response(
        build_error_payload(
            code=ErrorCode.SERVICE_UNAVAILABLE,
            message="서버가 종료 중이에요.",
            details={"draining": True},
            trace_id=trace_id,
        ),
        status=503,
        headers={REQUEST_ID_HEADER: trace_id},
    )
    # Suppress Django's django.request ERROR log for expected draining 503 responses.
    response._has_been_logged = True  # type: ignore[attr-defined]
    return response


class HealthStatusSerializer(serializers.Serializer):
    status = serializers.CharField()


class HealthView(APIView):
    """Liveness check endpoint without external I/O."""

    authentication_classes: list[Any] = []
    permission_classes: list[Any] = []
    http_method_names = ["get", "head", "options"]

    @extend_schema(
        summary="Liveness check",
        responses={
            200: HealthStatusSerializer,
            503: OpenApiResponse(
                response=ErrorEnvelopeSchemaSerializer,
                description="Server draining",
            ),
        },
    )
    def get(self, request: Request) -> Response:
        if is_draining():
            return _draining_health_response(request)
        return Response({"status": "ok"})


class ReadyView(APIView):
    """Readiness check verifying PostgreSQL SELECT 1 and Redis PING (cached 2s)."""

    authentication_classes: list[Any] = []
    permission_classes: list[Any] = []
    http_method_names = ["get", "head", "options"]

    @extend_schema(
        summary="Readiness check",
        responses={
            200: HealthStatusSerializer,
            503: OpenApiResponse(
                response=ErrorEnvelopeSchemaSerializer,
                description="Dependency failed",
            ),
        },
    )
    def get(self, request: Request) -> Response:
        if is_draining():
            return _draining_health_response(request)
        failed = health_checks.get_readiness_failures()
        if failed:
            raise ServiceUnavailable(
                code=ErrorCode.SERVICE_UNAVAILABLE,
                message="필수 의존성 연결을 확인할 수 없어요.",
                details={"failed": failed},
            )

        return Response({"status": "ok"})


def _is_api_path(path: str) -> bool:
    return path == "/api" or path.startswith("/api/")


def _json_error_response(
    request: HttpRequest,
    *,
    status_code: int,
    code: ErrorCode,
    message: str,
) -> JsonResponse:
    trace_id = resolve_trace_id(request)
    response = JsonResponse(
        build_error_payload(
            code=code,
            message=message,
            details={},
            trace_id=trace_id,
        ),
        status=status_code,
        json_dumps_params={"ensure_ascii": False},
    )
    response[REQUEST_ID_HEADER] = trace_id
    return response


@csrf_exempt
def api_not_found_view(request: HttpRequest) -> JsonResponse:
    """Catch-all 404 JSON response for unmatched /api/* routes (including DEBUG=True)."""
    return _json_error_response(
        request,
        status_code=404,
        code=ErrorCode.NOT_FOUND,
        message="요청한 리소스를 찾을 수 없어요.",
    )


def csrf_failure_view(request: HttpRequest, reason: str = "") -> HttpResponse:
    if _is_api_path(request.path):
        return _json_error_response(
            request,
            status_code=403,
            code=ErrorCode.FORBIDDEN,
            message="접근 권한이 없어요.",
        )
    from django.views.csrf import csrf_failure

    return csrf_failure(request, reason=reason)


def handler400(request: HttpRequest, exception: Exception) -> HttpResponse:
    if _is_api_path(request.path):
        return _json_error_response(
            request,
            status_code=400,
            code=ErrorCode.VALIDATION_FAILED,
            message="요청을 처리할 수 없어요.",
        )
    return django_defaults.bad_request(request, exception)


def handler403(request: HttpRequest, exception: Exception) -> HttpResponse:
    if _is_api_path(request.path):
        return _json_error_response(
            request,
            status_code=403,
            code=ErrorCode.FORBIDDEN,
            message="접근 권한이 없어요.",
        )
    return django_defaults.permission_denied(request, exception)


def handler404(request: HttpRequest, exception: Exception) -> HttpResponse:
    if _is_api_path(request.path):
        return api_not_found_view(request)
    return django_defaults.page_not_found(request, exception)


def handler500(request: HttpRequest) -> HttpResponse:
    if _is_api_path(request.path):
        return _json_error_response(
            request,
            status_code=500,
            code=ErrorCode.INTERNAL_ERROR,
            message="서버 내부 오류가 발생했어요.",
        )
    return django_defaults.server_error(request)
