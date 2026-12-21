from __future__ import annotations

from django.conf import settings
from django.db.models import QuerySet
from drf_spectacular.utils import (
    OpenApiParameter,
    OpenApiResponse,
    extend_schema,
    extend_schema_view,
)
from rest_framework.generics import ListAPIView
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.common.authentication import BearerAuthentication
from apps.common.cache import cached_public_get
from apps.common.exceptions import NotFound, ValidationFailed
from apps.common.pagination import DomainCursorPagination
from apps.common.ratelimit import attach_rate_limit_header, enforce_ip_rate_limit
from apps.common.schema import ErrorEnvelopeSchemaSerializer
from apps.labs.models import Experiment, ExperimentStatus
from apps.labs.validators import parse_slug_query_param
from apps.quizzes import services as quiz_services
from apps.quizzes.models import ExperimentProgress, Question, QuestionSource, QuizAttempt
from apps.quizzes.serializers import (
    ExperimentProgressSerializer,
    ExperimentProgressUpdateSerializer,
    ExperimentQuestionsResponseSerializer,
    MyAttemptItemSerializer,
    MyLabSummarySerializer,
    MyProgressItemSerializer,
    MyProgressResponseSerializer,
    QuestionAttemptRequestSerializer,
    QuestionAttemptResultSerializer,
    QuestionHintResponseSerializer,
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


class QuestionAttemptView(APIView):
    """POST /api/v1/questions/{id}/attempts — Grade answer (optional auth, anon IP rate limit)."""

    authentication_classes = [BearerAuthentication]
    permission_classes = [AllowAny]
    http_method_names = ["post", "options"]

    @extend_schema(
        operation_id="quizzes_question_attempt_submit",
        tags=["questions"],
        summary="Submit and grade a quiz attempt",
        description=(
            "퀴즈 답안을 채점하고 정답·해설·오개념을 반환합니다. "
            "로그인 시 풀이 기록 저장·진행도 갱신 및 이메일 인증 사용자에 한해 "
            "지도교수 작업을 발행합니다. 비로그인은 저장 없이 채점만 수행하며 "
            "IP당 분당 요청 수 제한(`quiz_anon`)이 적용됩니다."
        ),
        request=QuestionAttemptRequestSerializer,
        responses={
            200: OpenApiResponse(
                response=QuestionAttemptResultSerializer,
                description="Grading result and explanation",
            ),
            400: OpenApiResponse(
                response=ErrorEnvelopeSchemaSerializer,
                description="Validation failed (`VALIDATION_FAILED`)",
            ),
            401: OpenApiResponse(
                response=ErrorEnvelopeSchemaSerializer,
                description="Invalid or expired token (`AUTH_REQUIRED` / `AUTH_TOKEN_EXPIRED`)",
            ),
            404: OpenApiResponse(
                response=ErrorEnvelopeSchemaSerializer,
                description="Question not found, unverified, or draft experiment (`NOT_FOUND`)",
            ),
            429: OpenApiResponse(
                response=ErrorEnvelopeSchemaSerializer,
                description="Anonymous rate limit exceeded (`RATE_LIMITED`)",
            ),
        },
    )
    def post(self, request: Request, question_id: int) -> Response:
        is_logged_in = bool(request.user and request.user.is_authenticated)
        rl_result = None
        if not is_logged_in:
            rl_result = enforce_ip_rate_limit(
                request,
                "quiz_anon",
                settings.QUIZ_ANON_RATE_LIMIT_PER_MIN,
            )

        serializer = QuestionAttemptRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        validated = serializer.validated_data

        payload = quiz_services.submit_question_attempt(
            user=request.user if is_logged_in else None,
            question_id=question_id,
            answer=validated["answer"],
            context=validated["context"],
            hint_level=validated["hint_level"],
            elapsed_ms=validated["elapsed_ms"],
        )
        response = Response(QuestionAttemptResultSerializer(payload).data)
        return attach_rate_limit_header(response, rl_result)


class QuestionHintView(APIView):
    """GET /api/v1/questions/{id}/hints/{level} — Static 3-level hint lookup (no DB write)."""

    authentication_classes = [BearerAuthentication]
    permission_classes = [AllowAny]
    http_method_names = ["get", "head", "options"]

    @extend_schema(
        operation_id="quizzes_question_hint_get",
        tags=["questions"],
        summary="Get a static hint (level 1-3) for a question",
        description=(
            "퀴즈의 정적 힌트(1~3단계)를 반환합니다. 열람 기록은 별도로 저장하지 않으며(D37), "
            "비로그인 요청에는 IP당 분당 요청 수 제한(`quiz_anon`)이 적용됩니다."
        ),
        responses={
            200: OpenApiResponse(
                response=QuestionHintResponseSerializer,
                description="Static hint at requested level",
            ),
            400: OpenApiResponse(
                response=ErrorEnvelopeSchemaSerializer,
                description="Hint level out of range (`VALIDATION_FAILED`)",
            ),
            401: OpenApiResponse(
                response=ErrorEnvelopeSchemaSerializer,
                description="Invalid or expired token (`AUTH_REQUIRED` / `AUTH_TOKEN_EXPIRED`)",
            ),
            404: OpenApiResponse(
                response=ErrorEnvelopeSchemaSerializer,
                description="Question or hint level not found (`NOT_FOUND`)",
            ),
            429: OpenApiResponse(
                response=ErrorEnvelopeSchemaSerializer,
                description="Anonymous rate limit exceeded (`RATE_LIMITED`)",
            ),
        },
    )
    def get(self, request: Request, question_id: int, level: int) -> Response:
        is_logged_in = bool(request.user and request.user.is_authenticated)
        rl_result = None
        if not is_logged_in:
            rl_result = enforce_ip_rate_limit(
                request,
                "quiz_anon",
                settings.QUIZ_ANON_RATE_LIMIT_PER_MIN,
            )

        payload = quiz_services.get_question_hint(question_id=question_id, level=level)
        response = Response(QuestionHintResponseSerializer(payload).data)
        return attach_rate_limit_header(response, rl_result)


class MyProgressListView(APIView):
    """GET /api/v1/me/progress — Lightweight per-experiment progress list (excludes last_state)."""

    authentication_classes = [BearerAuthentication]
    permission_classes = [IsAuthenticated]
    http_method_names = ["get", "head", "options"]

    @extend_schema(
        operation_id="quizzes_me_progress_list",
        tags=["my_lab"],
        summary="List my experiment progress",
        description=(
            "로그인한 사용자의 실험별 진행 상태 목록을 `last_state` 없이 반환합니다. "
            "`building_slug` 쿼리로 특정 연구동만 필터링할 수 있습니다."
        ),
        parameters=[
            OpenApiParameter(
                name="building_slug",
                type=str,
                location=OpenApiParameter.QUERY,
                required=False,
                description="Optional building slug filter",
            ),
        ],
        responses={
            200: OpenApiResponse(
                response=MyProgressResponseSerializer,
                description="Per-experiment progress list",
            ),
            400: OpenApiResponse(
                response=ErrorEnvelopeSchemaSerializer,
                description="Invalid query parameter (`VALIDATION_FAILED`)",
            ),
            401: OpenApiResponse(
                response=ErrorEnvelopeSchemaSerializer,
                description="Authentication required (`AUTH_REQUIRED` / `AUTH_TOKEN_EXPIRED`)",
            ),
        },
    )
    def get(self, request: Request) -> Response:
        qs = (
            ExperimentProgress.objects.select_related("experiment__building")
            .prefetch_related("experiment__experiment_concepts__concept")
            .filter(
                user=request.user,
                experiment__status=ExperimentStatus.PUBLISHED,
            )
        )
        building_slug = parse_slug_query_param(
            request.query_params,
            "building_slug",
            label="건물 slug",
        )
        if building_slug is not None:
            qs = qs.filter(experiment__building__slug=building_slug)

        items = list(qs.order_by("-last_visited_at", "-id"))
        return Response({"progress": MyProgressItemSerializer(items, many=True).data})


class MyLabSummaryView(APIView):
    """GET /api/v1/me/lab — 내 연구실 요약(진척도·최근 실험·약점 개념·복습·커뮤니티 수)."""

    authentication_classes = [BearerAuthentication]
    permission_classes = [IsAuthenticated]
    http_method_names = ["get", "head", "options"]

    @extend_schema(
        operation_id="quizzes_me_lab_retrieve",
        tags=["my_lab"],
        summary="Get my lab summary",
        description=(
            "S20 내 연구실·T5 단말기 요약용. 열린 연구동별 published 실험 진척도, "
            "최근 실험 5개, 최근 30일 약점 개념 5개(뒤에 맞힌 오답 제외), "
            "오늘(KST)까지 복습할 개념 수, 내 글·팔로잉·팔로워 수를 반환합니다."
        ),
        responses={
            200: OpenApiResponse(response=MyLabSummarySerializer, description="My lab summary"),
            401: OpenApiResponse(
                response=ErrorEnvelopeSchemaSerializer,
                description="Authentication required (`AUTH_REQUIRED` / `AUTH_TOKEN_EXPIRED`)",
            ),
        },
    )
    def get(self, request: Request) -> Response:
        summary = quiz_services.get_my_lab_summary(user=request.user)
        return Response(MyLabSummarySerializer(summary).data)


def _parse_bool_query_param(raw: str, *, field_name: str) -> bool:
    normalized = raw.strip().lower()
    if normalized == "true":
        return True
    if normalized == "false":
        return False
    raise ValidationFailed(details={field_name: ["true 또는 false만 입력할 수 있어요."]})


@extend_schema_view(
    get=extend_schema(
        operation_id="quizzes_me_attempts_list",
        tags=["my_lab"],
        summary="List my quiz attempts (cursor paginated)",
        description=(
            "로그인한 사용자의 퀴즈 풀이 기록을 최신순 커서 페이지네이션으로 반환합니다. "
            "`experiment_slug`, `is_correct` 쿼리 필터를 지원합니다."
        ),
        parameters=[
            OpenApiParameter(
                name="experiment_slug",
                type=str,
                location=OpenApiParameter.QUERY,
                required=False,
                description="Optional experiment slug filter",
            ),
            OpenApiParameter(
                name="is_correct",
                type=bool,
                location=OpenApiParameter.QUERY,
                required=False,
                description="Optional correctness filter (true/false)",
            ),
        ],
        responses={
            200: OpenApiResponse(
                response=MyAttemptItemSerializer(many=True),
                description="Cursor-paginated quiz attempts",
            ),
            400: OpenApiResponse(
                response=ErrorEnvelopeSchemaSerializer,
                description="Invalid query or cursor parameter (`VALIDATION_FAILED`)",
            ),
            401: OpenApiResponse(
                response=ErrorEnvelopeSchemaSerializer,
                description="Authentication required (`AUTH_REQUIRED` / `AUTH_TOKEN_EXPIRED`)",
            ),
        },
    )
)
class MyAttemptListView(ListAPIView):
    """GET /api/v1/me/attempts — Cursor-paginated newest-first quiz attempt history."""

    authentication_classes = [BearerAuthentication]
    permission_classes = [IsAuthenticated]
    http_method_names = ["get", "head", "options"]
    pagination_class = DomainCursorPagination
    pagination_domain_key = "attempts"
    cursor_ordering = ("-created_at", "-id")
    serializer_class = MyAttemptItemSerializer

    def get_queryset(self) -> QuerySet[QuizAttempt]:
        if getattr(self, "swagger_fake_view", False):
            return QuizAttempt.objects.none()

        qs = QuizAttempt.objects.select_related("question__experiment__building").filter(
            user=self.request.user
        )
        experiment_slug = parse_slug_query_param(
            self.request.query_params,
            "experiment_slug",
            label="실험 slug",
        )
        if experiment_slug is not None:
            qs = qs.filter(question__experiment__slug=experiment_slug)

        if "is_correct" in self.request.query_params:
            raw_correct = self.request.query_params.get("is_correct", "")
            is_correct = _parse_bool_query_param(raw_correct, field_name="is_correct")
            qs = qs.filter(is_correct=is_correct)

        return qs
