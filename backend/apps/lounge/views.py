from __future__ import annotations

from typing import Any

from drf_spectacular.utils import OpenApiParameter, OpenApiResponse, extend_schema
from rest_framework import status
from rest_framework.permissions import AllowAny, BasePermission
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.models import User
from apps.common.pagination import DomainCursorPagination
from apps.common.permissions import IsEmailVerified
from apps.common.ratelimit import attach_rate_limit_header
from apps.lounge import serializers as s
from apps.lounge import services
from apps.lounge.models import Post, PostLike

_READ_METHODS = ("GET", "HEAD", "OPTIONS")


class _PublicReadVerifiedWrite(APIView):
    """GET is public (optional Bearer for ``liked_by_me``); writes need a verified email."""

    def get_permissions(self) -> list[BasePermission]:
        if self.request.method in _READ_METHODS:
            return [AllowAny()]
        return [IsEmailVerified()]


def _user_or_none(request: Request) -> User | None:
    return request.user if isinstance(request.user, User) else None


def _post_detail_response(request: Request, post: Post, *, pending: int = 0) -> dict[str, Any]:
    user = _user_or_none(request)
    liked = PostLike.objects.filter(post_id=post.pk, user_id=user.pk).exists() if user else None
    context = {
        "pending_views": pending,
        "liked_by_me": liked,
        "user_id": user.pk if user else None,
    }
    return s.PostDetailSerializer(post, context=context).data


_CURSOR_PARAMS = [
    OpenApiParameter(name="cursor", type=str, required=False),
    OpenApiParameter(name="limit", type=int, required=False),
]


class PostListCreateView(_PublicReadVerifiedWrite):
    http_method_names = ["get", "post", "options"]
    # APIView ignores pagination_class at runtime; drf-spectacular reads it (with
    # pagination_domain_key) to declare the real ``{data: {posts: [...]}, meta: {next_cursor}}``.
    pagination_class = DomainCursorPagination
    pagination_domain_key = "posts"
    cursor_ordering = "-id"

    @extend_schema(
        operation_id="lounge_posts_list",
        summary="List lounge posts (cursor; category·q·author filters)",
        parameters=[
            OpenApiParameter(name="category", type=str, enum=["question", "free", "conference"]),
            OpenApiParameter(name="q", type=str, description="제목·본문 검색(최대 100자)"),
            OpenApiParameter(
                name="author", type=str, description="작성자 닉네임 또는 `me`(로그인 필요)"
            ),
            OpenApiParameter(
                name="tag", type=str, description="미지원(F-LAB 이후) — 보내면 400 (D63)"
            ),
            *_CURSOR_PARAMS,
        ],
        responses={200: s.PostListItemSerializer(many=True)},
    )
    def get(self, request: Request) -> Response:
        query = s.PostListQuerySerializer(data=request.query_params)
        query.is_valid(raise_exception=True)
        data = query.validated_data
        qs = services.list_posts(
            services.PostFilters(
                category=data.get("category") or None,
                q=data.get("q") or None,
                author=(data.get("author") or "").strip() or None,
            ),
            user=request.user,
        )
        paginator = self.pagination_class()
        page = paginator.paginate_queryset(qs, request, view=self)
        assert page is not None
        return paginator.get_paginated_response(s.PostListItemSerializer(page, many=True).data)

    @extend_schema(
        operation_id="lounge_posts_create",
        summary="Create a lounge post (question·free; 10/min per user)",
        request=s.PostCreateSerializer,
        responses={201: s.PostDetailSerializer},
    )
    def post(self, request: Request) -> Response:
        payload = s.PostCreateSerializer(data=request.data)
        payload.is_valid(raise_exception=True)
        post, rl = services.create_post(user=request.user, **payload.validated_data)
        response = Response(_post_detail_response(request, post), status=status.HTTP_201_CREATED)
        return attach_rate_limit_header(response, rl)


class PostDetailView(_PublicReadVerifiedWrite):
    http_method_names = ["get", "patch", "delete", "options"]

    @extend_schema(
        operation_id="lounge_posts_retrieve",
        summary="Get a lounge post (counts a view)",
        responses={200: s.PostDetailSerializer},
    )
    def get(self, request: Request, post_id: int) -> Response:
        post = services.get_live_post(post_id)
        pending = services.record_view(post_id)
        return Response(_post_detail_response(request, post, pending=pending))

    @extend_schema(
        operation_id="lounge_posts_partial_update",
        summary="Edit own post",
        request=s.PostUpdateSerializer,
        responses={200: s.PostDetailSerializer},
    )
    def patch(self, request: Request, post_id: int) -> Response:
        payload = s.PostUpdateSerializer(data=request.data)
        payload.is_valid(raise_exception=True)
        post = services.update_post(
            user=request.user, post_id=post_id, changes=payload.validated_data
        )
        pending = services.pending_views(post_id)
        return Response(_post_detail_response(request, post, pending=pending))

    @extend_schema(
        operation_id="lounge_posts_destroy",
        summary="Soft-delete own post",
        responses={204: OpenApiResponse(description="삭제됨")},
    )
    def delete(self, request: Request, post_id: int) -> Response:
        services.delete_post(user=request.user, post_id=post_id)
        return Response(status=status.HTTP_204_NO_CONTENT)


class PostCommentListCreateView(_PublicReadVerifiedWrite):
    http_method_names = ["get", "post", "options"]
    # Schema-only, see PostListCreateView: ``{data: {comments: [...]}, meta: {next_cursor}}``.
    pagination_class = DomainCursorPagination
    pagination_domain_key = "comments"
    cursor_ordering = "id"

    @extend_schema(
        operation_id="lounge_post_comments_list",
        summary="List comments and replies of a post (oldest first)",
        parameters=_CURSOR_PARAMS,
        responses={200: s.CommentSerializer(many=True)},
    )
    def get(self, request: Request, post_id: int) -> Response:
        qs = services.list_comments(post_id)
        paginator = self.pagination_class()
        page = paginator.paginate_queryset(qs, request, view=self)
        assert page is not None
        return paginator.get_paginated_response(s.CommentSerializer(page, many=True).data)

    @extend_schema(
        operation_id="lounge_post_comments_create",
        summary="Comment on a post, or reply with parent_id (10/min per user)",
        request=s.CommentCreateSerializer,
        responses={201: s.CommentSerializer},
    )
    def post(self, request: Request, post_id: int) -> Response:
        payload = s.CommentCreateSerializer(data=request.data)
        payload.is_valid(raise_exception=True)
        comment, rl = services.create_comment(
            user=request.user,
            post_id=post_id,
            body=payload.validated_data["body"],
            parent_id=payload.validated_data["parent_id"],
        )
        response = Response(s.CommentSerializer(comment).data, status=status.HTTP_201_CREATED)
        return attach_rate_limit_header(response, rl)


class CommentDetailView(APIView):
    permission_classes = [IsEmailVerified]
    http_method_names = ["patch", "delete", "options"]

    @extend_schema(
        operation_id="lounge_comments_partial_update",
        summary="Edit own comment",
        request=s.CommentUpdateSerializer,
        responses={200: s.CommentSerializer},
    )
    def patch(self, request: Request, comment_id: int) -> Response:
        payload = s.CommentUpdateSerializer(data=request.data)
        payload.is_valid(raise_exception=True)
        comment = services.update_comment(
            user=request.user, comment_id=comment_id, body=payload.validated_data["body"]
        )
        return Response(s.CommentSerializer(comment).data)

    @extend_schema(
        operation_id="lounge_comments_destroy",
        summary="Soft-delete own comment",
        responses={204: OpenApiResponse(description="삭제됨")},
    )
    def delete(self, request: Request, comment_id: int) -> Response:
        services.delete_comment(user=request.user, comment_id=comment_id)
        return Response(status=status.HTTP_204_NO_CONTENT)


class PostLikeView(APIView):
    permission_classes = [IsEmailVerified]
    http_method_names = ["post", "delete", "options"]

    @extend_schema(
        operation_id="lounge_post_like_create",
        summary="Like a post (201 first time, 200 repeat)",
        request=None,
        responses={201: s.LikeResultSerializer, 200: s.LikeResultSerializer},
    )
    def post(self, request: Request, post_id: int) -> Response:
        created, like_count = services.like_post(user=request.user, post_id=post_id)
        data = s.LikeResultSerializer({"liked": True, "like_count": like_count}).data
        return Response(data, status=status.HTTP_201_CREATED if created else status.HTTP_200_OK)

    @extend_schema(
        operation_id="lounge_post_like_destroy",
        summary="Remove like (idempotent)",
        responses={204: OpenApiResponse(description="취소됨")},
    )
    def delete(self, request: Request, post_id: int) -> Response:
        services.unlike_post(user=request.user, post_id=post_id)
        return Response(status=status.HTTP_204_NO_CONTENT)


class PostAcceptedCommentView(APIView):
    permission_classes = [IsEmailVerified]
    http_method_names = ["put", "delete", "options"]

    @extend_schema(
        operation_id="lounge_post_accepted_comment_update",
        summary="Accept or change the answer of own question post",
        request=s.AcceptedCommentRequestSerializer,
        responses={200: s.PostDetailSerializer},
    )
    def put(self, request: Request, post_id: int) -> Response:
        payload = s.AcceptedCommentRequestSerializer(data=request.data)
        payload.is_valid(raise_exception=True)
        post = services.set_accepted_comment(
            user=request.user,
            post_id=post_id,
            comment_id=payload.validated_data["comment_id"],
        )
        pending = services.pending_views(post_id)
        return Response(_post_detail_response(request, post, pending=pending))

    @extend_schema(
        operation_id="lounge_post_accepted_comment_destroy",
        summary="Cancel the accepted answer",
        responses={204: OpenApiResponse(description="채택 취소됨")},
    )
    def delete(self, request: Request, post_id: int) -> Response:
        services.clear_accepted_comment(user=request.user, post_id=post_id)
        return Response(status=status.HTTP_204_NO_CONTENT)
