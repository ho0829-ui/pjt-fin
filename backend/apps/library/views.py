from __future__ import annotations

from django.conf import settings
from drf_spectacular.utils import OpenApiParameter, OpenApiResponse, extend_schema
from rest_framework.permissions import AllowAny
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.common.cache import cached_public_get
from apps.common.exceptions import NotFound
from apps.common.ratelimit import attach_rate_limit_header, enforce_ip_rate_limit
from apps.common.schema import ErrorEnvelopeSchemaSerializer
from apps.labs.validators import parse_slug_query_param
from apps.library import services
from apps.library.serializers import (
    LibraryDocIndexSerializer,
    LibraryDocSerializer,
    LibrarySearchQuerySerializer,
    LibrarySearchResponseSerializer,
)


class LibrarySearchView(APIView):
    """GET /api/v1/library/search — Public hybrid search over documents and concepts."""

    authentication_classes = []
    permission_classes = [AllowAny]
    http_method_names = ["get", "head", "options"]

    @extend_schema(
        operation_id="library_search",
        tags=["library"],
        summary="Search experiment documents and concept summaries",
        description=(
            "공개 실험 문서의 절(`kind=doc`)과 위키백과 개념 요약(`kind=concept`)을 함께 찾습니다. "
            "목업 모드·임베딩 실패·예산 초과면 `mode=keyword`로 200을 반환합니다. "
            "`concept` 결과에는 `source_url`과 `license`를 화면에 표시해야 합니다(CC BY-SA)."
        ),
        parameters=[
            OpenApiParameter(
                name="q",
                type=str,
                location=OpenApiParameter.QUERY,
                required=True,
                description="검색어. 공백을 정리한 뒤 1~100자",
            ),
            OpenApiParameter(
                name="building_slug",
                type=str,
                location=OpenApiParameter.QUERY,
                required=False,
                description="건물 slug. 모르는 slug는 빈 결과, 빈 값이나 잘못된 형식은 400",
            ),
            OpenApiParameter(
                name="limit",
                type=int,
                location=OpenApiParameter.QUERY,
                required=False,
                description="결과 수 (기본 10, 최소 1, 최대 20)",
            ),
        ],
        responses={
            200: OpenApiResponse(
                response=LibrarySearchResponseSerializer,
                description="Search results in rank order (no pagination)",
            ),
            400: OpenApiResponse(
                response=ErrorEnvelopeSchemaSerializer,
                description="Invalid query parameters (`VALIDATION_FAILED`)",
            ),
            429: OpenApiResponse(
                response=ErrorEnvelopeSchemaSerializer,
                description="Per-IP rate limit exceeded (`RATE_LIMITED`)",
            ),
        },
    )
    def get(self, request: Request) -> Response:
        # 제한을 넘은 요청이 임베딩 토큰을 쓰지 않도록 가장 먼저 검사한다
        rl_result = enforce_ip_rate_limit(
            request, "library_search", settings.LIBRARY_SEARCH_RATE_LIMIT_PER_MIN
        )
        query = LibrarySearchQuerySerializer(data=request.query_params)
        query.is_valid(raise_exception=True)
        building_slug = parse_slug_query_param(
            request.query_params, "building_slug", label="건물 slug"
        )

        payload = services.search_library(
            query.validated_data["q"],
            building_slug=building_slug,
            limit=query.validated_data["limit"],
        )
        response = Response(LibrarySearchResponseSerializer(payload).data)
        response["Cache-Control"] = "no-store"
        return attach_rate_limit_header(response, rl_result)


class LibraryDocListView(APIView):
    """GET /api/v1/library/docs — Published experiment documents grouped by building."""

    authentication_classes = []
    permission_classes = [AllowAny]
    http_method_names = ["get", "head", "options"]

    @extend_schema(
        operation_id="library_docs_list",
        tags=["library"],
        summary="List library documents by building",
        description=(
            "공개 실험이 있는 건물만 지도 순서(`sort_order`, `slug`)로, "
            "건물 안은 실험 순서로 반환합니다."
        ),
        responses={
            200: OpenApiResponse(
                response=LibraryDocIndexSerializer,
                description="Document index grouped by building",
            ),
        },
    )
    @cached_public_get("library")
    def get(self, request: Request) -> Response:
        del request
        return Response(LibraryDocIndexSerializer({"buildings": services.list_docs()}).data)


class LibraryDocDetailView(APIView):
    """GET /api/v1/library/docs/{slug} — Published experiment as a readable document."""

    authentication_classes = []
    permission_classes = [AllowAny]
    http_method_names = ["get", "head", "options"]

    @extend_schema(
        operation_id="library_doc_detail",
        tags=["library"],
        summary="Get library document",
        description=(
            "공개 실험의 본문(마크다운)·출처·개념·관련 강의 영상(최대 6개)을 반환합니다. "
            "draft 또는 없는 slug는 404를 반환합니다."
        ),
        responses={
            200: OpenApiResponse(
                response=LibraryDocSerializer,
                description="Library document",
            ),
            404: OpenApiResponse(
                response=ErrorEnvelopeSchemaSerializer,
                description="Document not found or not published (`NOT_FOUND`)",
            ),
        },
    )
    @cached_public_get("library")
    def get(self, request: Request, slug: str) -> Response:
        del request
        doc = services.get_doc(slug)
        if doc is None:
            raise NotFound(message="문서를 찾을 수 없어요.")
        return Response(LibraryDocSerializer(doc).data)
