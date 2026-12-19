from __future__ import annotations

from drf_spectacular.utils import OpenApiResponse, extend_schema
from rest_framework.permissions import IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.common.authentication import BearerAuthentication
from apps.common.schema import ErrorEnvelopeSchemaSerializer
from apps.recommendations.models import InterestProfile
from apps.recommendations.serializers import (
    InterestProfileResponseSerializer,
    InterestProfileUpdateSerializer,
)

INTEREST_BUILDING_BOOST = 1.2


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
