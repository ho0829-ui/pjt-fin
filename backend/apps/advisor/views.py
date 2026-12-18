from __future__ import annotations

from django.db.models import QuerySet
from drf_spectacular.utils import (
    OpenApiParameter,
    OpenApiResponse,
    extend_schema,
    extend_schema_view,
)
from rest_framework.generics import ListAPIView
from rest_framework.permissions import IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.advisor import services as advisor_services
from apps.advisor.models import Assignment, AssignmentStatus
from apps.advisor.serializers import (
    AdvisorAssignmentDetailSerializer,
    AdvisorAssignmentItemSerializer,
    AdvisorAssignmentPatchSerializer,
    TodayReviewsResponseSerializer,
)
from apps.common.authentication import BearerAuthentication
from apps.common.exceptions import ValidationFailed
from apps.common.pagination import DomainCursorPagination
from apps.common.schema import ErrorEnvelopeSchemaSerializer
from apps.labs.models import ExperimentStatus

_VALID_ASSIGNMENT_STATUSES = frozenset(AssignmentStatus.values)


@extend_schema_view(
    get=extend_schema(
        operation_id="advisor_assignments_list",
        tags=["advisor"],
        summary="List my advisor assignments (cursor paginated)",
        description=(
            "로그인한 사용자의 지도교수 과제 목록을 최신순 커서 페이지네이션으로 반환합니다. "
            "`status`(`assigned`/`done`/`expired`) 필터를 지원하며 "
            "이메일 미인증 사용자도 200을 반환합니다."
        ),
        parameters=[
            OpenApiParameter(
                name="status",
                type=str,
                location=OpenApiParameter.QUERY,
                required=False,
                enum=list(AssignmentStatus.values),
                description="Optional assignment status filter (assigned | done | expired)",
            ),
        ],
        responses={
            200: AdvisorAssignmentItemSerializer(many=True),
            400: OpenApiResponse(
                response=ErrorEnvelopeSchemaSerializer,
                description="Invalid status or cursor (`VALIDATION_FAILED`)",
            ),
            401: OpenApiResponse(
                response=ErrorEnvelopeSchemaSerializer,
                description="Authentication required (`AUTH_REQUIRED` / `AUTH_TOKEN_EXPIRED`)",
            ),
        },
    )
)
class AdvisorAssignmentListView(ListAPIView):
    """GET /api/v1/advisor/assignments — Cursor-paginated newest-first advisor assignments."""

    authentication_classes = [BearerAuthentication]
    permission_classes = [IsAuthenticated]
    http_method_names = ["get", "head", "options"]
    pagination_class = DomainCursorPagination
    pagination_domain_key = "assignments"
    cursor_ordering = ("-created_at", "-id")
    serializer_class = AdvisorAssignmentItemSerializer

    def get_queryset(self) -> QuerySet[Assignment]:
        if getattr(self, "swagger_fake_view", False):
            return Assignment.objects.none()

        qs = Assignment.objects.select_related("experiment", "experiment__building").filter(
            user=self.request.user,
            experiment__status=ExperimentStatus.PUBLISHED,
        )
        status_values = self.request.query_params.getlist("status")
        if len(status_values) > 1:
            raise ValidationFailed(
                details={"status": ["status 파라미터는 한 번만 입력할 수 있어요."]}
            )
        if len(status_values) == 1:
            raw_status = status_values[0].strip()
            if raw_status not in _VALID_ASSIGNMENT_STATUSES:
                raise ValidationFailed(
                    details={"status": ["status는 'assigned', 'done', 'expired' 중 하나여야 해요."]}
                )
            qs = qs.filter(status=raw_status)
        return qs


class AdvisorAssignmentDetailView(APIView):
    """GET / PATCH /api/v1/advisor/assignments/{id} — Assignment detail & completion."""

    authentication_classes = [BearerAuthentication]
    permission_classes = [IsAuthenticated]
    http_method_names = ["get", "patch", "head", "options"]

    @extend_schema(
        operation_id="advisor_assignments_retrieve",
        tags=["advisor"],
        summary="Get advisor assignment detail",
        description=(
            "지도교수 과제 상세 정보, 실험 타입 스키마로 검증된 `simulator_config`, "
            "그리고 확인 문제(`verified=true`, 공개 실험만, 최대 5개, "
            "`context=advisor`)를 반환합니다."
        ),
        responses={
            200: OpenApiResponse(
                response=AdvisorAssignmentDetailSerializer,
                description="Assignment detail with simulator_config and confirmation questions",
            ),
            401: OpenApiResponse(
                response=ErrorEnvelopeSchemaSerializer,
                description="Authentication required (`AUTH_REQUIRED` / `AUTH_TOKEN_EXPIRED`)",
            ),
            404: OpenApiResponse(
                response=ErrorEnvelopeSchemaSerializer,
                description="Assignment not found or belongs to another user (`NOT_FOUND`)",
            ),
        },
    )
    def get(self, request: Request, assignment_id: int) -> Response:
        detail = advisor_services.get_assignment_detail(
            user=request.user,
            assignment_id=assignment_id,
        )
        assignment: Assignment = detail["assignment"]
        payload = {
            **AdvisorAssignmentItemSerializer(assignment).data,
            "misconception_id": assignment.misconception_id,
            "simulator_config": assignment.simulator_config,
            "questions": detail["questions"],
        }
        return Response(AdvisorAssignmentDetailSerializer(payload).data)

    @extend_schema(
        operation_id="advisor_assignments_partial_update",
        tags=["advisor"],
        summary="Mark an advisor assignment as done (idempotent)",
        description=(
            "`{status: 'done'}` 요청으로 과제를 완료(`done`) 처리합니다. "
            "`assigned`/`expired` 모두 완료 처리되며, 이미 `done`이면 200으로 멱등 응답합니다."
        ),
        request=AdvisorAssignmentPatchSerializer,
        responses={
            200: OpenApiResponse(
                response=AdvisorAssignmentItemSerializer,
                description="Updated (or already done) assignment",
            ),
            400: OpenApiResponse(
                response=ErrorEnvelopeSchemaSerializer,
                description="Invalid status value (`VALIDATION_FAILED`)",
            ),
            401: OpenApiResponse(
                response=ErrorEnvelopeSchemaSerializer,
                description="Authentication required (`AUTH_REQUIRED` / `AUTH_TOKEN_EXPIRED`)",
            ),
            404: OpenApiResponse(
                response=ErrorEnvelopeSchemaSerializer,
                description="Assignment not found or belongs to another user (`NOT_FOUND`)",
            ),
        },
    )
    def patch(self, request: Request, assignment_id: int) -> Response:
        serializer = AdvisorAssignmentPatchSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        assignment = advisor_services.mark_assignment_done(
            user=request.user,
            assignment_id=assignment_id,
        )
        return Response(AdvisorAssignmentItemSerializer(assignment).data)


class AdvisorTodayReviewsView(APIView):
    """GET /api/v1/advisor/reviews/today — Due SM-2 concept reviews for KST today."""

    authentication_classes = [BearerAuthentication]
    permission_classes = [IsAuthenticated]
    http_method_names = ["get", "head", "options"]

    @extend_schema(
        operation_id="advisor_reviews_today",
        tags=["advisor"],
        summary="Get today's due concept reviews (KST)",
        description=(
            "KST 서비스 날짜 기준 `next_review_at < 내일 0시(KST)`인 복습 대상 개념 목록을 "
            "`next_review_at` 오름차순으로 최대 100개와 전체 개수(`total`)를 반환합니다. "
            "개념별로 관련 실험 최대 3개와 복습 문제 최대 3개(`context=review`)를 포함합니다."
        ),
        responses={
            200: OpenApiResponse(
                response=TodayReviewsResponseSerializer,
                description="Today's due reviews and total count",
            ),
            401: OpenApiResponse(
                response=ErrorEnvelopeSchemaSerializer,
                description="Authentication required (`AUTH_REQUIRED` / `AUTH_TOKEN_EXPIRED`)",
            ),
        },
    )
    def get(self, request: Request) -> Response:
        payload = advisor_services.get_today_reviews(user=request.user)
        return Response(TodayReviewsResponseSerializer(payload).data)
