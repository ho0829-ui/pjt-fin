from __future__ import annotations

from collections import Counter
from typing import Any

from django.db.models import Prefetch

from apps.assistant import rag
from apps.campus.models import Building
from apps.labs.models import Concept, Experiment, ExperimentStatus, Video
from apps.library.snippet import make_snippet
from apps.lounge.excerpt import make_excerpt

# 문서 하나에 보여 줄 강의 영상 수. 지금 데이터는 문서당 최대 4개라 모두 보이고,
# 개념이나 영상이 늘어도 YouTube 임베드가 본문보다 길어지지 않게 막는다.
MAX_DOC_VIDEOS = 6
# 한 문서의 절이 검색 결과를 다 차지하지 않게 한다
MAX_SECTIONS_PER_DOC = 2


def search_library(query: str, *, building_slug: str | None, limit: int) -> dict[str, Any]:
    """조교와 같은 검색 모듈로 공개 실험 절과 위키백과 개념 요약을 함께 찾는다."""
    found = rag.search(
        query,
        building_slug=building_slug,
        include_concepts=True,
        limit=rag.MAX_SEARCH_LIMIT,
    )
    results: list[dict[str, Any]] = []
    sections: Counter[str] = Counter()
    for hit in found.hits:
        item = _to_result(hit, query)
        if item is None:
            continue
        if item["kind"] == "doc":
            sections[item["doc_slug"]] += 1
            if sections[item["doc_slug"]] > MAX_SECTIONS_PER_DOC:
                continue
        results.append(item)
    return {"query": query, "mode": found.mode, "results": results[:limit]}


def _to_result(hit: rag.SearchHit, query: str) -> dict[str, Any] | None:
    # 청크 첫 줄은 제목이다(chunking.py). 제목은 따로 주므로 발췌에서는 뺀다
    body = hit.content.partition("\n\n")[2] or hit.content
    common = {"building_slug": hit.building_slug, "score": hit.score}
    if hit.experiment_slug is not None:
        return common | {
            "kind": "doc",
            "title": hit.experiment_title,
            "heading": make_excerpt(hit.heading, len(hit.heading)),
            "snippet": make_snippet(make_excerpt(body, len(body)), query),
            "doc_slug": hit.experiment_slug,
            "concept_slug": None,
            "source_url": None,
            "license": None,
        }
    if not (hit.concept_slug and hit.source_url and hit.license):
        # CC BY-SA 본문은 출처와 라이선스 없이 보여 줄 수 없다
        return None
    return common | {
        "kind": "concept",
        "title": hit.heading,
        "heading": None,
        # 위키백과 요약은 마크다운이 아니라 일반 글이다. `*.sys` 같은 글자를 지우지 않는다
        "snippet": make_snippet(" ".join(body.split()), query),
        "doc_slug": None,
        "concept_slug": hit.concept_slug,
        "source_url": hit.source_url,
        "license": hit.license,
    }


def list_docs() -> list[Building]:
    """공개 실험이 있는 건물과 그 실험 목록."""
    published = Experiment.objects.filter(status=ExperimentStatus.PUBLISHED)
    buildings = Building.objects.order_by("sort_order", "slug").prefetch_related(
        Prefetch(
            "experiments",
            queryset=published.defer("content", "config", "misconceptions", "sources").order_by(
                "sort_order", "slug"
            ),
            to_attr="published_experiments",
        )
    )
    return [building for building in buildings if building.published_experiments]


def get_doc(slug: str) -> Experiment | None:
    doc = (
        Experiment.objects.select_related("building")
        .filter(slug=slug, status=ExperimentStatus.PUBLISHED)
        .first()
    )
    if doc is None:
        return None
    doc.linked_concepts = list(
        Concept.objects.filter(experiment_concepts__experiment=doc).order_by("slug")
    )
    # 같은 영상이 여러 개념에 붙을 수 있다
    videos: dict[str, Video] = {}
    for video in Video.objects.filter(concept__in=doc.linked_concepts).order_by(
        "concept__slug", "youtube_id"
    ):
        videos.setdefault(video.youtube_id, video)
    doc.linked_videos = list(videos.values())[:MAX_DOC_VIDEOS]
    return doc
