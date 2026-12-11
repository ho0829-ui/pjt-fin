from __future__ import annotations

import logging
from typing import Any

from django.http import HttpRequest, HttpResponse, JsonResponse
from django.views import defaults as django_defaults
from drf_spectacular.utils import OpenApiResponse, extend_schema
from rest_framework import serializers
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.common import health as health_checks
from apps.common.exceptions import ErrorCode, ServiceUnavailable, build_error_payload
from apps.common.logging import REQUEST_ID_HEADER, resolve_trace_id

logger = logging.getLogger(__name__)


class HealthStatusSerializer(serializers.Serializer):
    status = serializers.CharField()


class HealthEnvelopeSerializer(serializers.Serializer):
    data = HealthStatusSerializer()
    meta = serializers.DictField()


class ReadyChecksSerializer(serializers.Serializer):
    database = serializers.CharField()
    redis = serializers.CharField()


class ReadyStatusSerializer(serializers.Serializer):
    status = serializers.CharField()
    checks = ReadyChecksSerializer()


class ReadyEnvelopeSerializer(serializers.Serializer):
    data = ReadyStatusSerializer()
    meta = serializers.DictField()


class ErrorDetailSerializer(serializers.Serializer):
    code = serializers.CharField()
    message = serializers.CharField()
    details = serializers.DictField()
    trace_id = serializers.CharField()


class ErrorEnvelopeSerializer(serializers.Serializer):
    error = ErrorDetailSerializer()


class HealthView(APIView):
    """Liveness check endpoint without external I/O."""

    authentication_classes: list[Any] = []
    permission_classes: list[Any] = []
    http_method_names = ["get", "head", "options"]

    @extend_schema(
        summary="Liveness check",
        responses={200: HealthEnvelopeSerializer},
    )
    def get(self, request: Request) -> Response:
        return Response({"status": "ok"})


class ReadyView(APIView):
    """Readiness check verifying PostgreSQL SELECT 1 and Redis PING."""

    authentication_classes: list[Any] = []
    permission_classes: list[Any] = []
    http_method_names = ["get", "head", "options"]

    @extend_schema(
        summary="Readiness check",
        responses={
            200: ReadyEnvelopeSerializer,
            503: OpenApiResponse(response=ErrorEnvelopeSerializer, description="Dependency failed"),
        },
    )
    def get(self, request: Request) -> Response:
        checks: dict[str, str] = {}
        failed: list[str] = []

        for name, probe in (
            ("database", health_checks.check_database),
            ("redis", health_checks.check_redis),
        ):
            try:
                probe()
                checks[name] = "ok"
            except Exception:
                logger.exception("Readiness check failed for %s", name)
                checks[name] = "unavailable"
                failed.append(name)

        if failed:
            raise ServiceUnavailable(
                code=ErrorCode.SERVICE_UNAVAILABLE,
                message="필수 의존성 연결을 확인할 수 없어요.",
                details={"failed": failed, "checks": checks},
            )

        return Response({"status": "ok", "checks": checks})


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


def api_not_found_view(request: HttpRequest) -> JsonResponse:
    """Catch-all 404 JSON response for unmatched /api/* routes (including DEBUG=True)."""
    return _json_error_response(
        request,
        status_code=404,
        code=ErrorCode.NOT_FOUND,
        message="요청한 리소스를 찾을 수 없어요.",
    )


def handler404(request: HttpRequest, exception: Exception) -> HttpResponse:
    if request.path.startswith("/api/"):
        return api_not_found_view(request)
    return django_defaults.page_not_found(request, exception)


def handler500(request: HttpRequest) -> HttpResponse:
    if request.path.startswith("/api/"):
        return _json_error_response(
            request,
            status_code=500,
            code=ErrorCode.INTERNAL_ERROR,
            message="서버 내부 오류가 발생했어요.",
        )
    return django_defaults.server_error(request)
