from __future__ import annotations

from typing import Any

from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from apps.campus.models import Building
from apps.labs.models import Experiment
from apps.labs.serializers import ConceptVideoItemSerializer, LabConceptSummarySerializer
from apps.library.snippet import SNIPPET_LENGTH

SEARCH_QUERY_MAX_LENGTH = 100
SEARCH_DEFAULT_LIMIT = 10
SEARCH_MAX_LIMIT = 20


class _SearchTextField(serializers.CharField):
    """이어진 공백을 하나로 줄인 뒤 길이를 검사하는 검색어 필드."""

    def to_internal_value(self, data: Any) -> str:
        return " ".join(super().to_internal_value(data).split())


class LibrarySearchQuerySerializer(serializers.Serializer[dict[str, Any]]):
    q = _SearchTextField(max_length=SEARCH_QUERY_MAX_LENGTH)
    limit = serializers.IntegerField(
        min_value=1,
        max_value=SEARCH_MAX_LIMIT,
        default=SEARCH_DEFAULT_LIMIT,
    )


# enum을 바로 쓰면 건물 `kind`와 이름이 겹쳐 기존 스키마 이름까지 바뀐다
@extend_schema_field(
    {"oneOf": [{"type": "string", "enum": ["doc"]}, {"type": "string", "enum": ["concept"]}]}
)
class _ResultKindField(serializers.ChoiceField):
    pass


class LibrarySearchResultSerializer(serializers.Serializer[dict[str, Any]]):
    kind = _ResultKindField(
        choices=["doc", "concept"],
        help_text="`doc` = 실험 문서의 한 절, `concept` = 위키백과 개념 요약",
    )
    title = serializers.CharField(help_text="실험 제목 또는 개념 이름")
    building_slug = serializers.CharField(allow_null=True)
    heading = serializers.CharField(allow_null=True, help_text="절 제목. `concept`이면 null")
    snippet = serializers.CharField(
        max_length=SNIPPET_LENGTH,
        help_text="HTML이 아닌 한 줄 글자. 잘린 쪽에는 `…`가 붙는다",
    )
    score = serializers.FloatField(help_text="순위를 정한 RRF 점수. 백분율이 아니다")
    doc_slug = serializers.CharField(allow_null=True, help_text="`concept`이면 null")
    concept_slug = serializers.CharField(allow_null=True, help_text="`doc`이면 null")
    source_url = serializers.CharField(
        allow_null=True,
        help_text="위키백과 출처 주소. `concept`이면 항상 있고 `doc`이면 null",
    )
    license = serializers.CharField(
        allow_null=True,
        help_text="출처 라이선스. `concept`이면 항상 있고 `doc`이면 null",
    )


class LibrarySearchResponseSerializer(serializers.Serializer[dict[str, Any]]):
    query = serializers.CharField(help_text="공백을 정리한 검색어")
    mode = serializers.ChoiceField(choices=["hybrid", "keyword"])
    results = LibrarySearchResultSerializer(many=True)


class LibraryDocSummarySerializer(serializers.ModelSerializer[Experiment]):
    type_key = serializers.CharField(source="type_id", read_only=True)

    class Meta:
        model = Experiment
        fields = ("slug", "title", "type_key", "difficulty", "is_flagship")


class LibraryBuildingDocsSerializer(serializers.ModelSerializer[Building]):
    docs = LibraryDocSummarySerializer(source="published_experiments", many=True, read_only=True)

    class Meta:
        model = Building
        fields = ("slug", "name", "color", "docs")


class LibraryDocIndexSerializer(serializers.Serializer[dict[str, Any]]):
    buildings = LibraryBuildingDocsSerializer(many=True)


class LibraryDocSourceSerializer(serializers.Serializer[dict[str, Any]]):
    title = serializers.CharField()
    url = serializers.CharField()
    license = serializers.CharField(allow_null=True)


class LibraryDocSerializer(serializers.ModelSerializer[Experiment]):
    """문서 읽기 화면. 시뮬레이터 `config`·오개념·퀴즈는 넣지 않는다."""

    building_slug = serializers.CharField(source="building.slug", read_only=True)
    building_name = serializers.CharField(source="building.name", read_only=True)
    type_key = serializers.CharField(source="type_id", read_only=True)
    sources = serializers.SerializerMethodField()
    concepts = LabConceptSummarySerializer(source="linked_concepts", many=True, read_only=True)
    videos = ConceptVideoItemSerializer(source="linked_videos", many=True, read_only=True)

    class Meta:
        model = Experiment
        fields = (
            "slug",
            "title",
            "building_slug",
            "building_name",
            "type_key",
            "difficulty",
            "content",
            "sources",
            "concepts",
            "videos",
            "updated_at",
        )

    @extend_schema_field(LibraryDocSourceSerializer(many=True))
    def get_sources(self, obj: Experiment) -> list[dict[str, str | None]]:
        return [
            {
                "title": str(item.get("title") or ""),
                "url": str(item.get("url") or ""),
                "license": str(item["license"]) if item.get("license") else None,
            }
            for item in obj.sources
            if isinstance(item, dict)
        ]
