from __future__ import annotations

import logging
import uuid
from typing import Any

from django.core.handlers.asgi import ASGIRequest
from django.http import StreamingHttpResponse
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiExample, OpenApiResponse, extend_schema
from rest_framework import status as http_status
from rest_framework.permissions import IsAuthenticated
from rest_framework.renderers import BaseRenderer
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.assistant import chat, content_sync, guards, proxy
from apps.assistant.models import Conversation, Message
from apps.assistant.serializers import (
    AdminAiCheckSerializer,
    AiUsageSerializer,
    ContentSyncAcceptedSerializer,
    ContentSyncRequestSerializer,
    ContentSyncStatusSerializer,
    TaChatRequestSerializer,
    TaConversationSerializer,
)
from apps.assistant.tasks import sync_and_embed_content_task
from apps.common.authentication import AssistantBearerAuthentication, BearerAuthentication
from apps.common.exceptions import ErrorCode, NotFound, ServiceUnavailable
from apps.common.logging import get_trace_id
from apps.common.permissions import IsAdminRole, IsEmailVerified
from apps.common.renderers import EnvelopeJSONRenderer
from apps.common.schema import ErrorEnvelopeSchemaSerializer
from apps.common.time import utc_now

logger = logging.getLogger(__name__)

TA_CONVERSATION_HISTORY_LIMIT = 200


class EventStreamRenderer(BaseRenderer):
    """Accept `text/event-stream` requests on SSE views; errors still serialize as JSON."""

    media_type = "text/event-stream"
    format = "sse"
    charset = "utf-8"

    def render(
        self,
        data: Any,
        accepted_media_type: str | None = None,
        renderer_context: dict[str, Any] | None = None,
    ) -> bytes:
        response = renderer_context.get("response") if renderer_context else None
        if response is not None and getattr(response, "status_code", 200) >= 400:
            response["Content-Type"] = "application/json"
            return EnvelopeJSONRenderer().render(data, "application/json", renderer_context)
        if isinstance(data, bytes):
            return data
        return str(data or "").encode("utf-8")


class MyAiUsageView(APIView):
    """GET /api/v1/me/ai-usage — Today's per-user AI usage & global mode/budget status (D61)."""

    authentication_classes = [AssistantBearerAuthentication]
    permission_classes = [IsAuthenticated]
    http_method_names = ["get", "head", "options"]

    @extend_schema(
        tags=["assistant"],
        summary="Get my daily AI usage",
        description=(
            "로그인한 사용자의 KST 서비스 날짜 기준 오늘 AI 질문 사용량, 일일 한도, "
            "남은 횟수, 제한 없음 여부(`unlimited`, 관리자만 true), 현재 AI 모드(`mock`/`live`), "
            "전체 예산 초과 여부를 조회합니다. "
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
                            "unlimited": False,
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
        data = guards.get_ai_usage_summary(
            int(request.user.pk),
            unlimited=guards.has_unlimited_ai(request.user),
        )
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


class AdminContentSyncView(APIView):
    """GET / POST /api/v1/admin/content/sync — Admin content sync status & trigger (A3, D53)."""

    authentication_classes = [BearerAuthentication]
    permission_classes = [IsAuthenticated, IsAdminRole]
    http_method_names = ["get", "post", "head", "options"]

    @extend_schema(
        operation_id="admin_content_sync_status",
        tags=["admin"],
        summary="Get content sync status",
        description=(
            "관리자 전용. 대기 중인 동기화 수(`pending`), Redis `content:sync:last` 마지막 결과, "
            "최근 DLQ 실패 최대 10건을 반환합니다."
        ),
        responses={
            200: OpenApiResponse(
                response=ContentSyncStatusSerializer,
                description="Current content sync status",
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
                description="Redis dependency unavailable (`SERVICE_UNAVAILABLE`)",
            ),
        },
    )
    def get(self, request: Request) -> Response:
        del request
        return Response(content_sync.get_content_sync_status())

    @extend_schema(
        operation_id="admin_content_sync_trigger",
        tags=["admin"],
        summary="Trigger manual content sync & RAG embedding",
        description=(
            "관리자 전용. `assistant.sync_and_embed_content` Celery 작업을 접수하고 "
            "`202 Accepted`와 작업 ID(`message_id`)를 반환합니다."
        ),
        request=ContentSyncRequestSerializer,
        responses={
            202: OpenApiResponse(
                response=ContentSyncAcceptedSerializer,
                description="Content sync task accepted",
            ),
            400: OpenApiResponse(
                response=ErrorEnvelopeSchemaSerializer,
                description="Invalid request body (`VALIDATION_FAILED`)",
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
                description="Task broker unavailable (`SERVICE_UNAVAILABLE`)",
            ),
        },
    )
    def post(self, request: Request) -> Response:
        serializer = ContentSyncRequestSerializer(data=request.data or {})
        serializer.is_valid(raise_exception=True)
        only: str | None = serializer.validated_data.get("only")
        force: bool = bool(serializer.validated_data.get("force", False))

        task_id = str(uuid.uuid4())
        requested_at = utc_now()
        trace_id = get_trace_id()
        headers = {"trace_id": trace_id} if trace_id else {}

        content_sync.mark_sync_pending(task_id)
        try:
            sync_and_embed_content_task.apply_async(
                task_id=task_id,
                kwargs={
                    "only": only,
                    "force": force,
                    "ref": None,
                    "requested_by": f"user:{request.user.id}",
                },
                headers=headers,
            )
        except Exception:
            content_sync.clear_sync_pending(task_id)
            logger.exception(
                "Failed to enqueue %s task_id=%s", content_sync.CONTENT_SYNC_TASK_NAME, task_id
            )
            raise ServiceUnavailable(
                code=ErrorCode.SERVICE_UNAVAILABLE,
                message="콘텐츠 동기화 작업을 접수할 수 없어요. 잠시 후 다시 시도해 주세요.",
            ) from None

        return Response(
            {
                "message_id": task_id,
                "requested_at": requested_at.isoformat(),
                "only": only,
                "force": force,
            },
            status=http_status.HTTP_202_ACCEPTED,
        )


class TaChatView(APIView):
    """POST /api/v1/ta/chat — AI TA RAG SSE streaming chat (04-api.md, 06-ai.md §1·§4)."""

    authentication_classes = [AssistantBearerAuthentication]
    permission_classes = [IsAuthenticated, IsEmailVerified]
    renderer_classes = [EnvelopeJSONRenderer, EventStreamRenderer]
    http_method_names = ["post", "options"]

    @extend_schema(
        operation_id="ta_chat_stream",
        tags=["assistant"],
        summary="Ask AI TA with SSE streaming",
        description=(
            "로그인 및 이메일 인증이 필수입니다(비로그인 401, 게스트 403 `GUEST_NOT_ALLOWED`, "
            "이메일 미인증 403 `EMAIL_NOT_VERIFIED`). "
            "힌트 3단계(1: 되묻기 300, 2: 개념 힌트 500, 3: 정답·설명 800)에 따라 "
            "SSE(`text/event-stream`)로 `meta` → `token`… → `sources` → `done` 이벤트를 "
            "스트리밍합니다. 일일 한도·전체 예산 초과 시 `meta` 없이 `error` 1건만 보냅니다."
        ),
        request=TaChatRequestSerializer,
        responses={
            (200, "text/event-stream"): OpenApiResponse(
                response=OpenApiTypes.STR,
                description="SSE stream (`meta`, `token`, `sources`, `done`, `error`)",
            ),
            400: OpenApiResponse(
                response=ErrorEnvelopeSchemaSerializer,
                description="Validation failed or mismatched experiment (`VALIDATION_FAILED`)",
            ),
            401: OpenApiResponse(
                response=ErrorEnvelopeSchemaSerializer,
                description="Authentication required (`AUTH_REQUIRED` / `AUTH_TOKEN_EXPIRED`)",
            ),
            403: OpenApiResponse(
                response=ErrorEnvelopeSchemaSerializer,
                description=(
                    "Guest (`GUEST_NOT_ALLOWED`) or unverified email (`EMAIL_NOT_VERIFIED`)"
                ),
            ),
            404: OpenApiResponse(
                response=ErrorEnvelopeSchemaSerializer,
                description="Experiment or conversation not found (`NOT_FOUND`)",
            ),
            429: OpenApiResponse(
                response=ErrorEnvelopeSchemaSerializer,
                description="Per-user RPM limit exceeded (`RATE_LIMITED`)",
            ),
            503: OpenApiResponse(
                response=ErrorEnvelopeSchemaSerializer,
                description="AI proxy unavailable or live config missing (`AI_UNAVAILABLE`)",
            ),
        },
    )
    def post(self, request: Request) -> StreamingHttpResponse:
        serializer = TaChatRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        raw_request = getattr(request, "_request", request)
        is_async = isinstance(raw_request, ASGIRequest)

        prepared = chat.prepare_ta_chat(
            user=request.user,
            experiment_slug=data["experiment_slug"],
            conversation_id=data["conversation_id"],
            message=data["message"],
            hint_level=data["hint_level"],
            simulator_state=data["simulator_state"],
            is_async=is_async,
        )

        response = StreamingHttpResponse(
            prepared.stream,
            status=http_status.HTTP_200_OK,
            content_type="text/event-stream; charset=utf-8",
        )
        response["Cache-Control"] = "no-cache"
        response["X-Accel-Buffering"] = "no"
        if prepared.rate_limit_remaining is not None:
            response["X-RateLimit-Remaining"] = str(prepared.rate_limit_remaining)
        return response


class TaConversationDetailView(APIView):
    """GET /api/v1/ta/conversations/{id} — Own TA conversation history (recent 200 messages)."""

    authentication_classes = [AssistantBearerAuthentication]
    permission_classes = [IsAuthenticated]
    http_method_names = ["get", "head", "options"]

    @extend_schema(
        operation_id="ta_conversation_detail",
        tags=["assistant"],
        summary="Get my AI TA conversation history",
        description=(
            "로그인한 본인의 AI 조교 대화 기록 최근 200개를 시간순으로 반환합니다. "
            "토큰 수·지연 시간은 노출하지 않으며, 남의 대화·없는 ID는 404를 반환합니다."
        ),
        responses={
            200: OpenApiResponse(
                response=TaConversationSerializer,
                description="Conversation history (up to 200 most recent messages)",
            ),
            401: OpenApiResponse(
                response=ErrorEnvelopeSchemaSerializer,
                description="Authentication required (`AUTH_REQUIRED` / `AUTH_TOKEN_EXPIRED`)",
            ),
            403: OpenApiResponse(
                response=ErrorEnvelopeSchemaSerializer,
                description="Guest accounts cannot access AI endpoints (`GUEST_NOT_ALLOWED`)",
            ),
            404: OpenApiResponse(
                response=ErrorEnvelopeSchemaSerializer,
                description="Conversation not found or belongs to another user (`NOT_FOUND`)",
            ),
        },
    )
    def get(self, request: Request, conversation_id: str) -> Response:
        try:
            parsed_id = uuid.UUID(conversation_id)
        except ValueError:
            raise NotFound(message="대화를 찾을 수 없어요.") from None

        conv = (
            Conversation.objects.select_related("experiment")
            .filter(id=parsed_id, user_id=request.user.id)
            .first()
        )
        if conv is None:
            raise NotFound(message="대화를 찾을 수 없어요.")

        recent_ids = list(
            Message.objects.filter(conversation=conv)
            .order_by("-created_at", "-id")
            .values_list("id", flat=True)[:TA_CONVERSATION_HISTORY_LIMIT]
        )
        messages = list(Message.objects.filter(id__in=recent_ids).order_by("created_at", "id"))
        payload = {
            "conversation_id": conv.id,
            "experiment_slug": conv.experiment.slug if conv.experiment_id else None,
            "messages": messages,
        }
        return Response(TaConversationSerializer(payload).data)
