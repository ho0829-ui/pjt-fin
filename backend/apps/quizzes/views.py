from __future__ import annotations

from drf_spectacular.utils import OpenApiResponse, extend_schema
from rest_framework.permissions import AllowAny
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.common.cache import cached_public_get
from apps.common.exceptions import NotFound
from apps.common.schema import ErrorEnvelopeSchemaSerializer
from apps.labs.models import Experiment, ExperimentStatus
from apps.quizzes.models import Question, QuestionSource
from apps.quizzes.serializers import (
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
