from __future__ import annotations

from typing import Any

from drf_spectacular.utils import extend_schema
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.common.permissions import IsAdminRole
from apps.control_room import serializers as s
from apps.control_room import services


def _serialize_metrics(data: dict[str, Any]) -> dict[str, Any]:
    return s.ControlRoomMetricsSerializer(data).data


class ControlRoomMetricsView(APIView):
    authentication_classes: list[Any] = []
    permission_classes = [AllowAny]
    http_method_names = ["get", "options"]

    @extend_schema(
        operation_id="control_room_metrics_retrieve",
        summary="Service metrics for the control room (S24, shared 5 s copy, redis_only)",
        responses={200: s.ControlRoomMetricsSerializer},
    )
    def get(self, request: Request) -> Response:
        data = services.get_metrics(serialize=_serialize_metrics)
        response = Response(data)
        response["Cache-Control"] = f"public, max-age={services.METRICS_CACHE_TTL_SEC}"
        return response


class ControlRoomCacheView(APIView):
    # Check order (04-api): auth 401 -> admin 403 -> CONTROL_ROOM_DEMO 403 demo_only.
    permission_classes = [IsAuthenticated, IsAdminRole]
    http_method_names = ["put", "options"]

    @extend_schema(
        operation_id="control_room_cache_update",
        summary="Turn the public GET response cache off/on for a demo (admin, demo only)",
        request=s.CacheToggleRequestSerializer,
        responses={200: s.CacheToggleStateSerializer},
    )
    def put(self, request: Request) -> Response:
        services.ensure_demo_enabled()
        payload = s.CacheToggleRequestSerializer(data=request.data)
        payload.is_valid(raise_exception=True)
        state = services.toggle_cache(
            enabled=payload.validated_data["cache_enabled"],
            duration_sec=payload.validated_data["duration_sec"],
            user_id=request.user.id,
        )
        response = Response(s.CacheToggleStateSerializer(state).data)
        response["Cache-Control"] = "no-store"
        return response
