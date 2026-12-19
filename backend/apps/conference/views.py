from __future__ import annotations

from typing import Any

from django.db.models import QuerySet
from drf_spectacular.utils import (
    OpenApiParameter,
    OpenApiResponse,
    extend_schema,
    extend_schema_view,
)
from rest_framework import status
from rest_framework.generics import ListAPIView
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.common.authentication import BearerAuthentication
from apps.common.pagination import DomainCursorPagination
from apps.common.permissions import IsAdminRole
from apps.common.ratelimit import attach_rate_limit_header
from apps.common.schema import ErrorEnvelopeSchemaSerializer
from apps.conference import serializers as s
from apps.conference import services
from apps.conference.models import Follow, Submission, SubmissionStatus
from apps.conference.permissions import PublicReadAuthenticatedWrite


class ConferenceCursorPagination(DomainCursorPagination):
    """DomainCursorPagination supporting per-request dynamic ordering from view."""

    def get_ordering(self, request: Request, queryset: Any, view: Any) -> tuple[str, ...]:
        get_view_ordering = getattr(view, "get_cursor_ordering", None)
        if callable(get_view_ordering):
            return tuple(get_view_ordering(request))
        return super().get_ordering(request, queryset, view)


@extend_schema_view(
    get=extend_schema(
        operation_id="conference_submissions_list",
        tags=["conference"],
        summary="List accepted conference submissions (cursor paginated)",
        parameters=[
            OpenApiParameter(
                name="sort",
                type=str,
                enum=["latest", "likes"],
                required=False,
                description="정렬 기준 (기본 latest)",
            ),
            OpenApiParameter(
                name="type_key",
                type=str,
                enum=["cpu_scheduler", "url_journey", "db_index", "hash_table"],
                required=False,
                description="시뮬레이터 실험 타입 필터",
            ),
        ],
        responses={
            200: OpenApiResponse(response=s.SubmissionGalleryItemSerializer(many=True)),
            400: OpenApiResponse(response=ErrorEnvelopeSchemaSerializer),
        },
    ),
)
class SubmissionListCreateView(ListAPIView):
    """GET / POST /api/v1/submissions — Accepted gallery list & new config submission."""

    authentication_classes = [BearerAuthentication]
    permission_classes = [PublicReadAuthenticatedWrite]
    http_method_names = ["get", "post", "head", "options"]
    pagination_class = ConferenceCursorPagination
    pagination_domain_key = "submissions"
    serializer_class = s.SubmissionGalleryItemSerializer

    def get_cursor_ordering(self, request: Request) -> tuple[str, ...]:
        sort = request.query_params.get("sort", "latest")
        if sort == "likes":
            return ("-like_count", "-id")
        return ("-created_at", "-id")

    def get_queryset(self) -> QuerySet[Submission]:
        if getattr(self, "swagger_fake_view", False):
            return Submission.objects.none()
        query = s.SubmissionGalleryQuerySerializer(data=self.request.query_params)
        query.is_valid(raise_exception=True)
        return services.list_gallery_submissions(
            type_key=query.validated_data.get("type_key"),
            viewer=self.request.user,
        )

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


class SubmissionLikeView(APIView):
    """POST / DELETE /api/v1/submissions/{submission_id}/like."""

    authentication_classes = [BearerAuthentication]
    permission_classes = [IsAuthenticated]
    http_method_names = ["post", "delete", "options"]

    @extend_schema(
        operation_id="conference_submission_like_create",
        tags=["conference"],
        summary="Like an accepted conference submission (201 first time, 200 repeat)",
        request=None,
        responses={
            201: OpenApiResponse(response=s.SubmissionLikeResultSerializer),
            200: OpenApiResponse(response=s.SubmissionLikeResultSerializer),
            401: OpenApiResponse(response=ErrorEnvelopeSchemaSerializer),
            404: OpenApiResponse(response=ErrorEnvelopeSchemaSerializer),
        },
    )
    def post(self, request: Request, submission_id: int) -> Response:
        created, like_count = services.like_submission(
            user=request.user,
            submission_id=submission_id,
        )
        data = s.SubmissionLikeResultSerializer({"liked": True, "like_count": like_count}).data
        return Response(data, status=status.HTTP_201_CREATED if created else status.HTTP_200_OK)

    @extend_schema(
        operation_id="conference_submission_like_destroy",
        tags=["conference"],
        summary="Unlike an accepted conference submission (idempotent 204)",
        responses={
            204: OpenApiResponse(description="취소됨"),
            401: OpenApiResponse(response=ErrorEnvelopeSchemaSerializer),
            404: OpenApiResponse(response=ErrorEnvelopeSchemaSerializer),
        },
    )
    def delete(self, request: Request, submission_id: int) -> Response:
        services.unlike_submission(user=request.user, submission_id=submission_id)
        return Response(status=status.HTTP_204_NO_CONTENT)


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


class ResearcherProfileView(APIView):
    """GET /api/v1/researchers/{nickname} — Public researcher profile."""

    authentication_classes = [BearerAuthentication]
    permission_classes = [AllowAny]
    http_method_names = ["get", "head", "options"]

    @extend_schema(
        operation_id="conference_researchers_retrieve",
        tags=["conference"],
        summary="Get a researcher's public profile (case-insensitive nickname)",
        responses={
            200: OpenApiResponse(response=s.ResearcherProfileSerializer),
            404: OpenApiResponse(response=ErrorEnvelopeSchemaSerializer),
        },
    )
    def get(self, request: Request, nickname: str) -> Response:
        profile = services.get_researcher_profile(nickname=nickname, viewer=request.user)
        return Response(s.ResearcherProfileSerializer(profile).data)


class ResearcherFollowView(APIView):
    """POST / DELETE /api/v1/researchers/{nickname}/follow."""

    authentication_classes = [BearerAuthentication]
    permission_classes = [IsAuthenticated]
    http_method_names = ["post", "delete", "options"]

    @extend_schema(
        operation_id="conference_researchers_follow_create",
        tags=["conference"],
        summary="Follow a researcher (201 first time, 200 repeat; self 400)",
        request=None,
        responses={
            201: OpenApiResponse(response=s.FollowResultSerializer),
            200: OpenApiResponse(response=s.FollowResultSerializer),
            400: OpenApiResponse(response=ErrorEnvelopeSchemaSerializer),
            401: OpenApiResponse(response=ErrorEnvelopeSchemaSerializer),
            404: OpenApiResponse(response=ErrorEnvelopeSchemaSerializer),
        },
    )
    def post(self, request: Request, nickname: str) -> Response:
        created, followers_count = services.follow_researcher(
            user=request.user,
            nickname=nickname,
        )
        data = s.FollowResultSerializer(
            {"following": True, "followers_count": followers_count}
        ).data
        return Response(data, status=status.HTTP_201_CREATED if created else status.HTTP_200_OK)

    @extend_schema(
        operation_id="conference_researchers_follow_destroy",
        tags=["conference"],
        summary="Unfollow a researcher (idempotent 204)",
        responses={
            204: OpenApiResponse(description="언팔로우됨"),
            401: OpenApiResponse(response=ErrorEnvelopeSchemaSerializer),
            404: OpenApiResponse(response=ErrorEnvelopeSchemaSerializer),
        },
    )
    def delete(self, request: Request, nickname: str) -> Response:
        services.unfollow_researcher(user=request.user, nickname=nickname)
        return Response(status=status.HTTP_204_NO_CONTENT)


@extend_schema_view(
    get=extend_schema(
        operation_id="conference_me_following_list",
        tags=["my_lab"],
        summary="List researchers I follow (cursor paginated)",
        responses={
            200: OpenApiResponse(response=s.FollowResearcherItemSerializer(many=True)),
            401: OpenApiResponse(response=ErrorEnvelopeSchemaSerializer),
        },
    )
)
class MyFollowingListView(ListAPIView):
    """GET /api/v1/me/following — Cursor-paginated list of followed active researchers."""

    authentication_classes = [BearerAuthentication]
    permission_classes = [IsAuthenticated]
    http_method_names = ["get", "head", "options"]
    pagination_class = ConferenceCursorPagination
    pagination_domain_key = "researchers"
    cursor_ordering = ("-created_at", "-id")
    serializer_class = s.FollowResearcherItemSerializer

    def get_queryset(self) -> QuerySet[Follow]:
        if getattr(self, "swagger_fake_view", False):
            return Follow.objects.none()
        return services.list_my_following(user=self.request.user)


@extend_schema_view(
    get=extend_schema(
        operation_id="conference_me_followers_list",
        tags=["my_lab"],
        summary="List researchers following me (cursor paginated)",
        responses={
            200: OpenApiResponse(response=s.FollowResearcherItemSerializer(many=True)),
            401: OpenApiResponse(response=ErrorEnvelopeSchemaSerializer),
        },
    )
)
class MyFollowersListView(ListAPIView):
    """GET /api/v1/me/followers — Cursor-paginated list of active followers."""

    authentication_classes = [BearerAuthentication]
    permission_classes = [IsAuthenticated]
    http_method_names = ["get", "head", "options"]
    pagination_class = ConferenceCursorPagination
    pagination_domain_key = "researchers"
    cursor_ordering = ("-created_at", "-id")
    serializer_class = s.FollowResearcherItemSerializer

    def get_queryset(self) -> QuerySet[Follow]:
        if getattr(self, "swagger_fake_view", False):
            return Follow.objects.none()
        return services.list_my_followers(user=self.request.user)


@extend_schema_view(
    get=extend_schema(
        operation_id="conference_admin_submissions_list",
        tags=["admin"],
        summary="List conference submissions for admin review (cursor paginated)",
        parameters=[
            OpenApiParameter(
                name="status",
                type=str,
                enum=["reviewing", "accepted", "rejected"],
                required=False,
                description="검수 상태 필터 (기본 reviewing; reviewing은 오래된 순)",
            ),
        ],
        responses={
            200: OpenApiResponse(response=s.AdminSubmissionSerializer(many=True)),
            400: OpenApiResponse(response=ErrorEnvelopeSchemaSerializer),
            401: OpenApiResponse(response=ErrorEnvelopeSchemaSerializer),
            403: OpenApiResponse(response=ErrorEnvelopeSchemaSerializer),
        },
    )
)
class AdminSubmissionListView(ListAPIView):
    """GET /api/v1/admin/submissions — Admin review queue (oldest first when reviewing)."""

    authentication_classes = [BearerAuthentication]
    permission_classes = [IsAuthenticated, IsAdminRole]
    http_method_names = ["get", "head", "options"]
    pagination_class = ConferenceCursorPagination
    pagination_domain_key = "submissions"
    serializer_class = s.AdminSubmissionSerializer

    def get_cursor_ordering(self, request: Request) -> tuple[str, ...]:
        resolved_status = getattr(self, "_resolved_status", None)
        if resolved_status is None:
            resolved_status = request.query_params.get("status") or SubmissionStatus.REVIEWING
        if resolved_status == SubmissionStatus.REVIEWING:
            return ("created_at", "id")
        return ("-created_at", "-id")

    def get_queryset(self) -> QuerySet[Submission]:
        if getattr(self, "swagger_fake_view", False):
            return Submission.objects.none()
        query = s.AdminSubmissionListQuerySerializer(data=self.request.query_params)
        query.is_valid(raise_exception=True)
        resolved_status = query.validated_data["status"]
        self._resolved_status = resolved_status
        return services.list_admin_submissions(status_filter=resolved_status)


class AdminSubmissionReviewView(APIView):
    """PATCH /api/v1/admin/submissions/{submission_id} — Accept or reject a submission."""

    authentication_classes = [BearerAuthentication]
    permission_classes = [IsAuthenticated, IsAdminRole]
    http_method_names = ["patch", "options"]

    @extend_schema(
        operation_id="conference_admin_submissions_partial_update",
        tags=["admin"],
        summary="Accept or reject a reviewing conference submission",
        request=s.AdminSubmissionReviewSerializer,
        responses={
            200: OpenApiResponse(response=s.AdminSubmissionSerializer),
            400: OpenApiResponse(response=ErrorEnvelopeSchemaSerializer),
            401: OpenApiResponse(response=ErrorEnvelopeSchemaSerializer),
            403: OpenApiResponse(response=ErrorEnvelopeSchemaSerializer),
            404: OpenApiResponse(response=ErrorEnvelopeSchemaSerializer),
            409: OpenApiResponse(response=ErrorEnvelopeSchemaSerializer),
        },
    )
    def patch(self, request: Request, submission_id: int) -> Response:
        payload = s.AdminSubmissionReviewSerializer(data=request.data)
        payload.is_valid(raise_exception=True)
        submission = services.review_submission(
            submission_id=submission_id,
            decision=payload.validated_data["status"],
            review_note=payload.validated_data["review_note"],
            expected_updated_at=payload.validated_data.get("expected_updated_at"),
        )
        return Response(s.AdminSubmissionSerializer(submission).data)
