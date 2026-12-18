from __future__ import annotations

from django.db.models import Prefetch
from drf_spectacular.utils import OpenApiResponse, extend_schema
from rest_framework.permissions import AllowAny
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.campus.models import Building
from apps.campus.serializers import BuildingDetailSerializer
from apps.common.cache import cached_public_get
from apps.common.exceptions import NotFound
from apps.common.schema import ErrorEnvelopeSchemaSerializer
from apps.labs.models import Experiment, ExperimentConcept, ExperimentStatus


class BuildingDetailView(APIView):
    """GET /api/v1/buildings/{slug} — Public building detail with published experiments."""

    authentication_classes = []
    permission_classes = [AllowAny]
    http_method_names = ["get", "head", "options"]

    @extend_schema(
        operation_id="campus_building_detail",
        tags=["campus"],
        summary="Get building detail and published experiments",
        description=(
            "건물 정보와 공개(`published`) 실험 목록을 `sort_order`, `slug` 순으로 반환합니다. "
            "로그인 여부와 무관한 공개 캐시 응답이며 개인 진행도는 `/me/progress`를 사용합니다."
        ),
        responses={
            200: OpenApiResponse(
                response=BuildingDetailSerializer,
                description="Building detail with published experiments",
            ),
            404: OpenApiResponse(
                response=ErrorEnvelopeSchemaSerializer,
                description="Building not found (`NOT_FOUND`)",
            ),
        },
    )
    @cached_public_get("campus")
    def get(self, request: Request, slug: str) -> Response:
        del request
        concept_prefetch = Prefetch(
            "experiment_concepts",
            queryset=ExperimentConcept.objects.select_related("concept").order_by("concept__slug"),
            to_attr="prefetched_experiment_concepts",
        )
        experiment_prefetch = Prefetch(
            "experiments",
            queryset=Experiment.objects.filter(status=ExperimentStatus.PUBLISHED)
            .order_by("sort_order", "slug")
            .prefetch_related(concept_prefetch),
            to_attr="published_experiments",
        )
        building = Building.objects.prefetch_related(experiment_prefetch).filter(slug=slug).first()
        if building is None:
            raise NotFound(message="건물을 찾을 수 없어요.")
        return Response(BuildingDetailSerializer(building).data)
