from __future__ import annotations

from django.db.models import Prefetch
from drf_spectacular.utils import OpenApiParameter, OpenApiResponse, extend_schema
from rest_framework.permissions import AllowAny
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.campus.models import Building
from apps.common.cache import cached_public_get
from apps.common.exceptions import NotFound, ValidationFailed
from apps.common.schema import ErrorEnvelopeSchemaSerializer
from apps.labs.models import (
    Concept,
    ConceptPrerequisite,
    ConceptSource,
    Experiment,
    ExperimentConcept,
    ExperimentStatus,
    Video,
)
from apps.labs.serializers import (
    ConceptDetailSerializer,
    ConceptGraphItemSerializer,
    ConceptListResponseSerializer,
    ConceptVideoItemSerializer,
    ConceptVideoListResponseSerializer,
    ExperimentDetailSerializer,
)


class ExperimentDetailView(APIView):
    """GET /api/v1/experiments/{slug} — Public published experiment detail."""

    authentication_classes = []
    permission_classes = [AllowAny]
    http_method_names = ["get", "head", "options"]

    @extend_schema(
        operation_id="labs_experiment_detail",
        tags=["experiments"],
        summary="Get published experiment detail",
        description=(
            "공개(`published`) 실험의 타입, 기본 config, 본문, 출처, 오개념(id·text), "
            "연결 개념을 반환합니다. draft 또는 없는 slug는 404를 반환합니다(D38)."
        ),
        responses={
            200: OpenApiResponse(
                response=ExperimentDetailSerializer,
                description="Published experiment detail",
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
        concept_prefetch = Prefetch(
            "experiment_concepts",
            queryset=ExperimentConcept.objects.select_related("concept").order_by("concept__slug"),
            to_attr="prefetched_experiment_concepts",
        )
        experiment = (
            Experiment.objects.select_related("building")
            .prefetch_related(concept_prefetch)
            .filter(slug=slug, status=ExperimentStatus.PUBLISHED)
            .first()
        )
        if experiment is None:
            raise NotFound(message="실험을 찾을 수 없어요.")
        return Response(ExperimentDetailSerializer(experiment).data)


class ConceptListView(APIView):
    """GET /api/v1/concepts — Full concept graph for T4 metro map (no pagination)."""

    authentication_classes = []
    permission_classes = [AllowAny]
    http_method_names = ["get", "head", "options"]

    @extend_schema(
        operation_id="labs_concepts_list",
        tags=["concepts"],
        summary="List concept graph nodes and prerequisites",
        description=(
            "학습 노선도(T4)용 전체 개념 그래프를 페이지네이션 없이 반환합니다. "
            "`building_slug` 필터에 빈 값이나 존재하지 않는 건물 slug가 오면 400을 반환합니다."
        ),
        parameters=[
            OpenApiParameter(
                name="building_slug",
                type=str,
                location=OpenApiParameter.QUERY,
                required=False,
                description="Filter concepts by building slug (empty or unknown -> 400)",
            ),
        ],
        responses={
            200: OpenApiResponse(
                response=ConceptListResponseSerializer,
                description="Concept graph node list",
            ),
            400: OpenApiResponse(
                response=ErrorEnvelopeSchemaSerializer,
                description="Invalid building_slug filter (`VALIDATION_FAILED`)",
            ),
        },
    )
    @cached_public_get("labs", query_params=("building_slug",))
    def get(self, request: Request) -> Response:
        qs = Concept.objects.select_related("building").prefetch_related(
            Prefetch(
                "prerequisite_links",
                queryset=ConceptPrerequisite.objects.select_related("prerequisite").order_by(
                    "prerequisite__slug"
                ),
                to_attr="prefetched_prerequisite_links",
            )
        )

        if "building_slug" in request.query_params:
            values = request.query_params.getlist("building_slug")
            if len(values) != 1 or not values[0].strip():
                raise ValidationFailed(
                    details={"building_slug": ["유효한 건물 slug를 입력해 주세요."]}
                )
            building_slug = values[0]
            if not Building.objects.filter(slug=building_slug).exists():
                raise ValidationFailed(details={"building_slug": ["존재하지 않는 건물 slug예요."]})
            qs = qs.filter(building__slug=building_slug)

        concepts = list(qs.order_by("slug"))
        return Response({"concepts": ConceptGraphItemSerializer(concepts, many=True).data})


class ConceptDetailView(APIView):
    """GET /api/v1/concepts/{slug} — Concept summary, sources, links, and published experiments."""

    authentication_classes = []
    permission_classes = [AllowAny]
    http_method_names = ["get", "head", "options"]

    @extend_schema(
        operation_id="labs_concept_detail",
        tags=["concepts"],
        summary="Get concept detail",
        description="개념 요약, 출처, 선행/후속 개념, 관련 공개 실험 목록을 반환합니다.",
        responses={
            200: OpenApiResponse(
                response=ConceptDetailSerializer,
                description="Concept detail",
            ),
            404: OpenApiResponse(
                response=ErrorEnvelopeSchemaSerializer,
                description="Concept not found (`NOT_FOUND`)",
            ),
        },
    )
    @cached_public_get("labs")
    def get(self, request: Request, slug: str) -> Response:
        del request
        concept = (
            Concept.objects.select_related("building")
            .prefetch_related(
                Prefetch(
                    "sources",
                    queryset=ConceptSource.objects.order_by("source_url"),
                ),
                Prefetch(
                    "prerequisite_links",
                    queryset=ConceptPrerequisite.objects.select_related(
                        "prerequisite__building"
                    ).order_by("prerequisite__slug"),
                    to_attr="prefetched_prerequisite_links",
                ),
                Prefetch(
                    "dependent_links",
                    queryset=ConceptPrerequisite.objects.select_related(
                        "concept__building"
                    ).order_by("concept__slug"),
                    to_attr="prefetched_dependent_links",
                ),
                Prefetch(
                    "experiment_concepts",
                    queryset=ExperimentConcept.objects.select_related(
                        "experiment__building"
                    ).filter(experiment__status=ExperimentStatus.PUBLISHED),
                    to_attr="prefetched_published_exp_links",
                ),
            )
            .filter(slug=slug)
            .first()
        )
        if concept is None:
            raise NotFound(message="개념을 찾을 수 없어요.")
        return Response(ConceptDetailSerializer(concept).data)


class ConceptVideoListView(APIView):
    """GET /api/v1/concepts/{slug}/videos — Public YouTube lecture video metadata for a concept."""

    authentication_classes = []
    permission_classes = [AllowAny]
    http_method_names = ["get", "head", "options"]

    @extend_schema(
        operation_id="labs_concept_videos_list",
        tags=["concepts"],
        summary="List concept lecture videos",
        description="개념에 연결된 YouTube 강의 영상 메타데이터 목록을 반환합니다.",
        responses={
            200: OpenApiResponse(
                response=ConceptVideoListResponseSerializer,
                description="Concept lecture videos",
            ),
            404: OpenApiResponse(
                response=ErrorEnvelopeSchemaSerializer,
                description="Concept not found (`NOT_FOUND`)",
            ),
        },
    )
    @cached_public_get("labs")
    def get(self, request: Request, slug: str) -> Response:
        del request
        concept = Concept.objects.filter(slug=slug).only("id").first()
        if concept is None:
            raise NotFound(message="개념을 찾을 수 없어요.")
        videos = list(Video.objects.filter(concept_id=concept.id).order_by("youtube_id"))
        return Response({"videos": ConceptVideoItemSerializer(videos, many=True).data})
