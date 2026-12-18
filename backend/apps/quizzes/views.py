from __future__ import annotations

from drf_spectacular.utils import OpenApiResponse, extend_schema
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.common.authentication import BearerAuthentication
from apps.common.cache import cached_public_get
from apps.common.exceptions import NotFound
from apps.common.schema import ErrorEnvelopeSchemaSerializer
from apps.labs.models import Experiment, ExperimentStatus
from apps.quizzes import services as quiz_services
from apps.quizzes.models import Question, QuestionSource
from apps.quizzes.serializers import (
    ExperimentProgressSerializer,
    ExperimentProgressUpdateSerializer,
    ExperimentQuestionsResponseSerializer,
    QuestionPublicItemSerializer,
)


class ExperimentQuestionListView(APIView):
    """GET /api/v1/experiments/{slug}/questions — Public content questions (no answers/hints)."""

    authentication_classes = []
    permission_classes = [AllowAny]
    http_method_names = ["get", "head", "options"]

    @extend_schema(
        operation_id="quizzes_experiment_questions_list",
        tags=["experiments"],
        summary="List experiment prediction questions",
        description=(
            "공개(`published`) 실험의 콘텐츠(`source=content`, `verified=true`) 퀴즈 목록을 "
            "정답·해설·힌트·오개념을 제외하고 반환합니다."
        ),
        responses={
            200: OpenApiResponse(
                response=ExperimentQuestionsResponseSerializer,
                description="Experiment questions without answers/hints/explanations",
            ),
            404: OpenApiResponse(
                response=ErrorEnvelopeSchemaSerializer,
                description="Experiment not found or not published (`NOT_FOUND`)",
            ),
        },
    )
    @cached_public_get("labs")
    def get(self, request: Request, slug: str) -> Response:
        del request
        experiment = (
            Experiment.objects.filter(slug=slug, status=ExperimentStatus.PUBLISHED)
            .only("id")
            .first()
        )
        if experiment is None:
            raise NotFound(message="실험을 찾을 수 없어요.")
        questions = list(
            Question.objects.filter(
                experiment_id=experiment.id,
                source=QuestionSource.CONTENT,
                verified=True,
            ).order_by("key", "id")
        )
        return Response({"questions": QuestionPublicItemSerializer(questions, many=True).data})


class ExperimentProgressView(APIView):
    """GET/PUT /api/v1/experiments/{slug}/progress — Authenticated user experiment progress."""

    authentication_classes = [BearerAuthentication]
    permission_classes = [IsAuthenticated]
    http_method_names = ["get", "put", "head", "options"]

    @extend_schema(
        operation_id="quizzes_experiment_progress_get",
        tags=["experiments"],
        summary="Get my progress for an experiment",
        description=(
            "로그인한 사용자의 특정 실험 진행 상태와 이어하기 `last_state`를 반환합니다. "
            "기록이 없으면 200으로 `status=not_started` 기본값을 반환합니다."
        ),
        responses={
            200: OpenApiResponse(
                response=ExperimentProgressSerializer,
                description="Experiment progress (or not_started default)",
            ),
            401: OpenApiResponse(
                response=ErrorEnvelopeSchemaSerializer,
                description="Authentication required (`AUTH_REQUIRED` / `AUTH_TOKEN_EXPIRED`)",
            ),
            404: OpenApiResponse(
                response=ErrorEnvelopeSchemaSerializer,
                description="Experiment not found or not published (`NOT_FOUND`)",
            ),
        },
    )
    def get(self, request: Request, slug: str) -> Response:
        payload = quiz_services.get_experiment_progress(user=request.user, experiment_slug=slug)
        return Response(ExperimentProgressSerializer(payload).data)

    @extend_schema(
        operation_id="quizzes_experiment_progress_put",
        tags=["experiments"],
        summary="Upsert my progress and resumable simulator state",
        description=(
            "실험 진행 상태(`in_progress` 또는 `completed`)와 `last_state`(4096바이트 이하, "
            "`type`이 실험 `type_key`와 일치)를 저장합니다. 상태 후퇴(`completed`→`in_progress`)는 "
            "무시되며 `best_score`와 `attempts`는 서버가 계산합니다."
        ),
        request=ExperimentProgressUpdateSerializer,
        responses={
            200: OpenApiResponse(
                response=ExperimentProgressSerializer,
                description="Saved experiment progress",
            ),
            400: OpenApiResponse(
                response=ErrorEnvelopeSchemaSerializer,
                description="Validation failed (`VALIDATION_FAILED`)",
            ),
            401: OpenApiResponse(
                response=ErrorEnvelopeSchemaSerializer,
                description="Authentication required (`AUTH_REQUIRED` / `AUTH_TOKEN_EXPIRED`)",
            ),
            404: OpenApiResponse(
                response=ErrorEnvelopeSchemaSerializer,
                description="Experiment not found or not published (`NOT_FOUND`)",
            ),
        },
    )
    def put(self, request: Request, slug: str) -> Response:
        serializer = ExperimentProgressUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        kwargs: dict[str, object] = {
            "user": request.user,
            "experiment_slug": slug,
            "status": serializer.validated_data["status"],
        }
        if "last_state" in serializer.validated_data:
            kwargs["last_state"] = serializer.validated_data["last_state"]
        payload = quiz_services.upsert_experiment_progress(**kwargs)
        return Response(ExperimentProgressSerializer(payload).data)
