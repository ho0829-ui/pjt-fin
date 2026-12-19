from __future__ import annotations

from django.conf import settings
from drf_spectacular.utils import OpenApiParameter, OpenApiResponse, extend_schema
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.common.authentication import BearerAuthentication
from apps.common.ratelimit import attach_rate_limit_header, enforce_ip_rate_limit
from apps.common.schema import ErrorEnvelopeSchemaSerializer
from apps.recommendations import services as recommendation_services
from apps.recommendations.models import InterestProfile, RecommendationContext
from apps.recommendations.serializers import (
    InterestProfileResponseSerializer,
    InterestProfileUpdateSerializer,
    RecommendationClickResponseSerializer,
    RecommendationListResponseSerializer,
    RecommendationQuerySerializer,
)

INTEREST_BUILDING_BOOST = 1.2
DEFAULT_ANON_RATE_LIMIT_PER_MIN = 30


class MyInterestsView(APIView):
    """PUT /api/v1/me/interests — Upsert T7 onboarding interest profile."""

    authentication_classes = [BearerAuthentication]
    permission_classes = [IsAuthenticated]
    http_method_names = ["put", "options"]

    @extend_schema(
        operation_id="recommendations_me_interests_put",
        tags=["recommendations"],
        summary="Upsert my interest profile (T7 onboarding)",
        description=(
            "T7 관심사 문답(선호 연구동 0~4개, 학습 목표, 자가 수준)을 생성하거나 교체합니다. "
            "추천 가중치 `weights`는 서버가 계산하며 요청 본문의 `weights`는 무시합니다."
        ),
        request=InterestProfileUpdateSerializer,
        responses={
            200: OpenApiResponse(
                response=InterestProfileResponseSerializer,
                description="Saved interest profile (without internal weights)",
            ),
            400: OpenApiResponse(
                response=ErrorEnvelopeSchemaSerializer,
                description="Validation failed (`VALIDATION_FAILED`)",
            ),
            401: OpenApiResponse(
                response=ErrorEnvelopeSchemaSerializer,
                description="Authentication required (`AUTH_REQUIRED` / `AUTH_TOKEN_EXPIRED`)",
            ),
        },
    )
    def put(self, request: Request) -> Response:
        serializer = InterestProfileUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        validated = serializer.validated_data

        preferred = validated["preferred_buildings"]
        weights = {
            "building_boost": {slug: INTEREST_BUILDING_BOOST for slug in preferred},
        }
        profile, _ = InterestProfile.objects.update_or_create(
            user=request.user,
            defaults={
                "preferred_buildings": preferred,
                "goal": validated["goal"],
                "level": validated["level"],
                "weights": weights,
            },
        )
        return Response(InterestProfileResponseSerializer(profile).data)


class RecommendationListView(APIView):
    """GET /api/v1/recommendations — Next experiment recommendations with impression logging."""

    authentication_classes = [BearerAuthentication]
    permission_classes = [AllowAny]
    http_method_names = ["get", "head", "options"]

    @extend_schema(
        operation_id="recommendations_list",
        tags=["recommendations"],
        summary="Get personalized or cold-start experiment recommendations",
        description=(
            "S14(실험 결과)·T1(단말기 홈)·S26(라운지 글) 맥락에 맞춰 다음 실험을 추천하고 "
            "노출 로그(`RecommendationLog`)를 기록합니다. 캐시하지 않으며 비로그인 요청에는 "
            "IP당 분당 요청 수 제한(`recommend_anon`)이 적용됩니다."
        ),
        parameters=[
            OpenApiParameter(
                name="context",
                type=str,
                location=OpenApiParameter.QUERY,
                required=True,
                enum=list(RecommendationContext.values),
                description="추천 위치 (`result`, `home`, `post`)",
            ),
            OpenApiParameter(
                name="experiment",
                type=str,
                location=OpenApiParameter.QUERY,
                required=False,
                description="`context=result`일 때 필수인 기준 실험 slug",
            ),
            OpenApiParameter(
                name="post",
                type=int,
                location=OpenApiParameter.QUERY,
                required=False,
                description="`context=post`일 때 필수인 라운지 게시글 양의 정수 ID",
            ),
            OpenApiParameter(
                name="limit",
                type=int,
                location=OpenApiParameter.QUERY,
                required=False,
                description="반환 개수 (기본 6, 최소 1, 최대 10)",
            ),
        ],
        responses={
            200: OpenApiResponse(
                response=RecommendationListResponseSerializer,
                description="Recommended experiments with impression log IDs and reasons",
            ),
            400: OpenApiResponse(
                response=ErrorEnvelopeSchemaSerializer,
                description="Invalid query parameters (`VALIDATION_FAILED`)",
            ),
            401: OpenApiResponse(
                response=ErrorEnvelopeSchemaSerializer,
                description="Invalid or expired token (`AUTH_REQUIRED` / `AUTH_TOKEN_EXPIRED`)",
            ),
            404: OpenApiResponse(
                response=ErrorEnvelopeSchemaSerializer,
                description="Source experiment or lounge post not found (`NOT_FOUND`)",
            ),
            429: OpenApiResponse(
                response=ErrorEnvelopeSchemaSerializer,
                description="Anonymous rate limit exceeded (`RATE_LIMITED`)",
            ),
        },
    )
    def get(self, request: Request) -> Response:
        is_logged_in = bool(request.user and request.user.is_authenticated)
        rl_result = None
        if not is_logged_in:
            anon_limit = int(
                getattr(
                    settings,
                    "RECOMMEND_ANON_RATE_LIMIT_PER_MIN",
                    DEFAULT_ANON_RATE_LIMIT_PER_MIN,
                )
            )
            rl_result = enforce_ip_rate_limit(request, "recommend_anon", anon_limit)

        query_serializer = RecommendationQuerySerializer(data=request.query_params)
        query_serializer.is_valid(raise_exception=True)
        validated = query_serializer.validated_data

        items = recommendation_services.get_recommendations(
            user=request.user if is_logged_in else None,
            context=validated["context"],
            experiment_slug=validated["experiment_slug"],
            post_id=validated["post_id"],
            limit=validated["limit"],
        )
        payload = RecommendationListResponseSerializer({"recommendations": items}).data
        response = Response(payload)
        response["Cache-Control"] = "no-store"
        return attach_rate_limit_header(response, rl_result)


class RecommendationClickView(APIView):
    """POST /api/v1/recommendations/{log_id}/clicks — Idempotent click logging."""

    authentication_classes = [BearerAuthentication]
    permission_classes = [AllowAny]
    http_method_names = ["post", "options"]

    @extend_schema(
        operation_id="recommendations_click_create",
        tags=["recommendations"],
        summary="Record a recommendation click (idempotent)",
        description=(
            "추천 노출 로그의 클릭 시각(`clicked_at`)을 기록합니다. 이미 기록된 경우 기존 시각을 "
            "유지하며 200을 반환합니다. 다른 사용자의 로그는 존재를 숨기기 위해 404를 반환합니다."
        ),
        request=None,
        responses={
            200: OpenApiResponse(
                response=RecommendationClickResponseSerializer,
                description="Click timestamp recorded or preserved",
            ),
            401: OpenApiResponse(
                response=ErrorEnvelopeSchemaSerializer,
                description="Invalid or expired token (`AUTH_REQUIRED` / `AUTH_TOKEN_EXPIRED`)",
            ),
            404: OpenApiResponse(
                response=ErrorEnvelopeSchemaSerializer,
                description="Recommendation log not found or owned by another user (`NOT_FOUND`)",
            ),
        },
    )
    def post(self, request: Request, log_id: int) -> Response:
        is_logged_in = bool(request.user and request.user.is_authenticated)
        payload = recommendation_services.record_recommendation_click(
            user=request.user if is_logged_in else None,
            log_id=log_id,
        )
        return Response(RecommendationClickResponseSerializer(payload).data)
