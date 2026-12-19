from __future__ import annotations

from typing import Any

from django.db.models import QuerySet
from drf_spectacular.utils import OpenApiResponse, extend_schema, extend_schema_view
from rest_framework import status
from rest_framework.generics import ListAPIView
from rest_framework.permissions import IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.common.authentication import BearerAuthentication
from apps.common.pagination import DomainCursorPagination
from apps.common.ratelimit import attach_rate_limit_header
from apps.common.schema import ErrorEnvelopeSchemaSerializer
from apps.conference import serializers as s
from apps.conference import services
from apps.conference.models import Submission
from apps.conference.permissions import PublicReadAuthenticatedWrite


class ConferenceCursorPagination(DomainCursorPagination):
    """DomainCursorPagination supporting per-request dynamic ordering from view."""

    def get_ordering(self, request: Request, queryset: Any, view: Any) -> tuple[str, ...]:
        get_view_ordering = getattr(view, "get_cursor_ordering", None)
        if callable(get_view_ordering):
            return tuple(get_view_ordering(request))
        return super().get_ordering(request, queryset, view)


class SubmissionListCreateView(APIView):
    """POST /api/v1/submissions (GET gallery added in next commit)."""

    authentication_classes = [BearerAuthentication]
    permission_classes = [PublicReadAuthenticatedWrite]
    http_method_names = ["post", "options"]

    @extend_schema(
        operation_id="conference_submissions_create",
        tags=["conference"],
        summary="Submit an experiment config to the conference (10/min per user)",
        request=s.SubmissionCreateSerializer,
        responses={
            201: OpenApiResponse(response=s.SubmissionDetailSerializer),
            400: OpenApiResponse(response=ErrorEnvelopeSchemaSerializer),
            401: OpenApiResponse(response=ErrorEnvelopeSchemaSerializer),
            429: OpenApiResponse(response=ErrorEnvelopeSchemaSerializer),
        },
    )
    def post(self, request: Request) -> Response:
        payload = s.SubmissionCreateSerializer(data=request.data)
        payload.is_valid(raise_exception=True)
        submission, rl = services.create_submission(user=request.user, **payload.validated_data)
        data = s.SubmissionDetailSerializer(
            submission,
            context={"liked_by_me": False, "include_review_note": True},
        ).data
        response = Response(data, status=status.HTTP_201_CREATED)
        return attach_rate_limit_header(response, rl)


class SubmissionDetailView(APIView):
    """GET / PATCH / DELETE /api/v1/submissions/{submission_id}."""

    authentication_classes = [BearerAuthentication]
    permission_classes = [PublicReadAuthenticatedWrite]
    http_method_names = ["get", "patch", "delete", "head", "options"]

    @extend_schema(
        operation_id="conference_submissions_retrieve",
        tags=["conference"],
        summary="Retrieve a conference submission (non-accepted visible only to author/admin)",
        responses={
            200: OpenApiResponse(response=s.SubmissionDetailSerializer),
            404: OpenApiResponse(response=ErrorEnvelopeSchemaSerializer),
        },
    )
    def get(self, request: Request, submission_id: int) -> Response:
        submission, liked_by_me, include_review_note = services.get_submission_for_viewer(
            submission_id=submission_id,
            viewer=request.user,
        )
        data = s.SubmissionDetailSerializer(
            submission,
            context={
                "liked_by_me": liked_by_me,
                "include_review_note": include_review_note,
            },
        ).data
        return Response(data)

    @extend_schema(
        operation_id="conference_submissions_partial_update",
        tags=["conference"],
        summary="Edit own reviewing/rejected submission (resets status to reviewing)",
        request=s.SubmissionUpdateSerializer,
        responses={
            200: OpenApiResponse(response=s.SubmissionDetailSerializer),
            400: OpenApiResponse(response=ErrorEnvelopeSchemaSerializer),
            401: OpenApiResponse(response=ErrorEnvelopeSchemaSerializer),
            404: OpenApiResponse(response=ErrorEnvelopeSchemaSerializer),
            409: OpenApiResponse(response=ErrorEnvelopeSchemaSerializer),
        },
    )
    def patch(self, request: Request, submission_id: int) -> Response:
        payload = s.SubmissionUpdateSerializer(data=request.data)
        payload.is_valid(raise_exception=True)
        submission = services.update_submission(
            user=request.user,
            submission_id=submission_id,
            changes=payload.validated_data,
        )
        data = s.SubmissionDetailSerializer(
            submission,
            context={"liked_by_me": False, "include_review_note": True},
        ).data
        return Response(data)

    @extend_schema(
        operation_id="conference_submissions_destroy",
        tags=["conference"],
        summary="Delete own reviewing/rejected submission",
        responses={
            204: OpenApiResponse(description="삭제됨"),
            401: OpenApiResponse(response=ErrorEnvelopeSchemaSerializer),
            404: OpenApiResponse(response=ErrorEnvelopeSchemaSerializer),
            409: OpenApiResponse(response=ErrorEnvelopeSchemaSerializer),
        },
    )
    def delete(self, request: Request, submission_id: int) -> Response:
        services.delete_submission(user=request.user, submission_id=submission_id)
        return Response(status=status.HTTP_204_NO_CONTENT)


@extend_schema_view(
    get=extend_schema(
        operation_id="conference_me_submissions_list",
        tags=["my_lab"],
        summary="List my conference submissions across all statuses (cursor paginated)",
        responses={
            200: OpenApiResponse(response=s.MySubmissionItemSerializer(many=True)),
            401: OpenApiResponse(response=ErrorEnvelopeSchemaSerializer),
        },
    )
)
class MySubmissionListView(ListAPIView):
    """GET /api/v1/me/submissions — Cursor-paginated list of own submissions."""

    authentication_classes = [BearerAuthentication]
    permission_classes = [IsAuthenticated]
    http_method_names = ["get", "head", "options"]
    pagination_class = ConferenceCursorPagination
    pagination_domain_key = "submissions"
    cursor_ordering = ("-created_at", "-id")
    serializer_class = s.MySubmissionItemSerializer

    def get_queryset(self) -> QuerySet[Submission]:
        if getattr(self, "swagger_fake_view", False):
            return Submission.objects.none()
        return services.list_my_submissions(user=self.request.user)
