from __future__ import annotations

from typing import Any

from drf_spectacular.utils import OpenApiExample, OpenApiResponse, extend_schema
from rest_framework.permissions import IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.assistant import guards, proxy
from apps.assistant.serializers import AdminAiCheckSerializer, AiUsageSerializer
from apps.common.authentication import AssistantBearerAuthentication, BearerAuthentication
from apps.common.permissions import IsAdminRole
from apps.common.schema import ErrorEnvelopeSchemaSerializer


class MyAiUsageView(APIView):
    """GET /api/v1/me/ai-usage — Today's per-user AI usage & global mode/budget status (D61)."""

    authentication_classes = [AssistantBearerAuthentication]
    permission_classes = [IsAuthenticated]
    http_method_names = ["get", "head", "options"]

    @extend_schema(
        tags=["assistant"],
        summary="Get my daily AI usage",
        auth=[{"BearerAuth": []}],
        description=(
            "로그인한 사용자의 KST 서비스 날짜 기준 오늘 AI 질문 사용량, 일일 한도, "
            "남은 횟수, 현재 AI 모드(`mock`/`live`), 전체 예산 초과 여부를 조회합니다. "
            "게스트 토큰은 `403 GUEST_NOT_ALLOWED`, 비로그인은 `401 AUTH_REQUIRED`를 반환합니다."
        ),
        responses={
            200: OpenApiResponse(
                response=AiUsageSerializer,
                description="Today's AI usage summary",
                examples=[
                    OpenApiExample(
                        "Normal usage",
                        value={
                            "used_today": 3,
                            "daily_limit": 30,
                            "remaining": 27,
                            "ai_mode": "mock",
                            "budget_exceeded": False,
                        },
                        response_only=True,
                    ),
                ],
            ),
            401: OpenApiResponse(
                response=ErrorEnvelopeSchemaSerializer,
                description="Authentication required (`AUTH_REQUIRED` / `AUTH_TOKEN_EXPIRED`)",
            ),
            403: OpenApiResponse(
                response=ErrorEnvelopeSchemaSerializer,
                description="Guest accounts cannot access AI endpoints (`GUEST_NOT_ALLOWED`)",
            ),
            503: OpenApiResponse(
                response=ErrorEnvelopeSchemaSerializer,
                description="Redis dependency unavailable (`SERVICE_UNAVAILABLE`)",
            ),
        },
    )
    def get(self, request: Request) -> Response:
        data = guards.get_ai_usage_summary(int(request.user.pk))
        return Response(data)


class AdminAiCheckView(APIView):
    """GET /api/v1/admin/ai/check — Admin GMS 5-item connection check via ai-proxy (A4, D61)."""

    authentication_classes = [BearerAuthentication]
    permission_classes = [IsAuthenticated, IsAdminRole]
    http_method_names = ["get", "head", "options"]

    @extend_schema(
        tags=["admin"],
        summary="Check GMS / AI proxy connection",
        description=(
            "관리자 전용 GMS 5항목(설정·연결·채팅·스트리밍·임베딩 차원) 연결 점검입니다. "
            "내부 `ai-proxy`의 `GET /internal/llm-check` 결과를 반환하며 비밀값·URL은 노출하지 "
            "않습니다."
        ),
        responses={
            200: OpenApiResponse(
                response=AdminAiCheckSerializer,
                description="5-item GMS connection check result",
                examples=[
                    OpenApiExample(
                        "Mock mode check",
                        value={
                            "ok": True,
                            "ai_mode": "mock",
                            "checked_at": "2026-12-12T00:00:00Z",
                            "checks": [
                                {
                                    "name": "config",
                                    "ok": True,
                                    "latency_ms": 0,
                                    "detail": (
                                        "목업 모드(LLM_MODE=mock): GMS 설정 점검 생략 (skipped)"
                                    ),
                                    "skipped": True,
                                    "expected_dimensions": None,
                                    "actual_dimensions": None,
                                }
                            ],
                        },
                        response_only=True,
                    ),
                ],
            ),
            401: OpenApiResponse(
                response=ErrorEnvelopeSchemaSerializer,
                description="Authentication required (`AUTH_REQUIRED` / `AUTH_TOKEN_EXPIRED`)",
            ),
            403: OpenApiResponse(
                response=ErrorEnvelopeSchemaSerializer,
                description="Admin role required (`FORBIDDEN`)",
            ),
            503: OpenApiResponse(
                response=ErrorEnvelopeSchemaSerializer,
                description="AI proxy unreachable or unavailable (`AI_UNAVAILABLE`)",
            ),
        },
    )
    def get(self, request: Request) -> Response:
        del request
        result: dict[str, Any] = proxy.llm_check()
        return Response(result)
