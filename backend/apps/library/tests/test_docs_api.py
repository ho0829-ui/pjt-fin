from __future__ import annotations

from typing import Any

import pytest
from django.contrib.admin.sites import AdminSite
from django.test import RequestFactory
from rest_framework.test import APIClient

from apps.common.cache import cache_off_key
from apps.common.redis import get_redis
from apps.labs.admin import ExperimentAdmin
from apps.labs.models import Experiment, ExperimentStatus
from apps.library.services import MAX_DOC_VIDEOS
from apps.library.tests.factories import (
    link,
    make_building,
    make_concept,
    make_experiment,
    make_video,
)

URL = "/api/v1/library/docs"
pytestmark = pytest.mark.django_db


def _get(client: APIClient, url: str) -> dict[str, Any]:
    response = client.get(url)
    assert response.status_code == 200, response.content
    return response.json()["data"]


def test_index_lists_published_docs_in_order(api_client: APIClient) -> None:
    network = make_building("network", 2)
    os_lab = make_building("os", 1)
    only_draft = make_building("db", 3)
    make_building("ds", 4)
    make_experiment(network, "tcp")
    make_experiment(os_lab, "b-second", sort_order=2)
    make_experiment(os_lab, "a-second", sort_order=2)
    make_experiment(os_lab, "first", sort_order=1, title="첫 문서", difficulty=3, is_flagship=True)
    make_experiment(os_lab, "hidden", status=ExperimentStatus.DRAFT)
    make_experiment(only_draft, "hidden-db", status=ExperimentStatus.DRAFT)

    buildings = _get(api_client, URL)["buildings"]

    assert [(b["slug"], [d["slug"] for d in b["docs"]]) for b in buildings] == [
        ("os", ["first", "a-second", "b-second"]),
        ("network", ["tcp"]),
    ]
    assert buildings[0]["name"] == "os 연구동"
    assert buildings[0]["color"] == "#F28C38"
    assert buildings[0]["docs"][0] == {
        "slug": "first",
        "title": "첫 문서",
        "type_key": "panel",
        "difficulty": 3,
        "is_flagship": True,
    }


def test_index_is_empty_without_published_docs(api_client: APIClient) -> None:
    assert _get(api_client, URL) == {"buildings": []}


def test_index_query_count_does_not_grow(
    api_client: APIClient, django_assert_num_queries: Any
) -> None:
    for b in range(4):
        building = make_building(f"lab-{b}", b)
        for e in range(5):
            make_experiment(building, f"exp-{b}-{e}")
    with django_assert_num_queries(2):
        assert len(_get(api_client, URL)["buildings"]) == 4


def test_doc_returns_reading_fields_only(
    api_client: APIClient, django_assert_num_queries: Any
) -> None:
    experiment = make_experiment(
        make_building("os"),
        "paging",
        title="페이징",
        difficulty=2,
        content="## 본문\n**그대로**",
        config={"answer": "internal"},
        misconceptions=[{"id": "m1", "text": "오개념"}],
        sources=[
            {"title": "위키", "url": "https://example.com/a", "license": "CC BY-SA 4.0"},
            {"title": "책", "url": "https://example.com/b"},
        ],
    )
    b_concept, a_concept = make_concept("b"), make_concept("a")
    link(experiment, b_concept, a_concept)
    make_video(b_concept, "vid-b")
    make_video(b_concept, "vid-shared")
    make_video(a_concept, "vid-shared")
    make_video(make_concept("unrelated"), "vid-other")

    with django_assert_num_queries(3):
        doc = _get(api_client, f"{URL}/paging")

    assert doc.pop("updated_at")
    videos = doc.pop("videos")
    assert [v["youtube_id"] for v in videos] == ["vid-shared", "vid-b"]
    concept_videos = _get(api_client, "/api/v1/concepts/b/videos")["videos"]
    assert set(videos[0]) == set(concept_videos[0])
    assert doc == {
        "slug": "paging",
        "title": "페이징",
        "building_slug": "os",
        "building_name": "os 연구동",
        "type_key": "panel",
        "difficulty": 2,
        "content": "## 본문\n**그대로**",
        "sources": [
            {"title": "위키", "url": "https://example.com/a", "license": "CC BY-SA 4.0"},
            {"title": "책", "url": "https://example.com/b", "license": None},
        ],
        "concepts": [
            {"id": a_concept.id, "slug": "a", "name": "a 이름"},
            {"id": b_concept.id, "slug": "b", "name": "b 이름"},
        ],
    }


def test_doc_videos_are_capped(api_client: APIClient, django_assert_num_queries: Any) -> None:
    experiment = make_experiment(make_building("os"), "paging")
    for i in range(MAX_DOC_VIDEOS + 2):
        concept = make_concept(f"c-{i}")
        link(experiment, concept)
        make_video(concept, f"vid-{i}")
    with django_assert_num_queries(3):
        doc = _get(api_client, f"{URL}/paging")
    assert len(doc["concepts"]) == MAX_DOC_VIDEOS + 2
    assert [v["youtube_id"] for v in doc["videos"]] == [f"vid-{i}" for i in range(MAX_DOC_VIDEOS)]


def test_draft_and_unknown_docs_are_404(api_client: APIClient) -> None:
    make_experiment(make_building("os"), "hidden", status=ExperimentStatus.DRAFT)
    for slug in ("hidden", "nowhere"):
        response = api_client.get(f"{URL}/{slug}")
        assert response.status_code == 404
        assert response.json()["error"]["code"] == "NOT_FOUND"


@pytest.mark.parametrize("path", ["", "/paging"])
def test_docs_are_cached_unless_cache_is_off(
    api_client: APIClient, django_assert_num_queries: Any, path: str
) -> None:
    make_experiment(make_building("os"), "paging")
    first = _get(api_client, URL + path)
    with django_assert_num_queries(0):
        assert _get(api_client, URL + path) == first

    get_redis().set(cache_off_key(), "1", ex=30)
    Experiment.objects.filter(slug="paging").update(title="바뀐 제목")
    assert "바뀐 제목" in str(_get(api_client, URL + path))


def test_unpublishing_in_admin_clears_the_cache(
    api_client: APIClient, django_capture_on_commit_callbacks: Any
) -> None:
    experiment = make_experiment(make_building("os"), "paging")
    assert _get(api_client, f"{URL}/paging")
    assert _get(api_client, URL)["buildings"]

    experiment.status = ExperimentStatus.DRAFT
    with django_capture_on_commit_callbacks(execute=True):
        ExperimentAdmin(Experiment, AdminSite()).save_model(
            RequestFactory().post("/"), experiment, form=None, change=True
        )

    assert api_client.get(f"{URL}/paging").status_code == 404
    assert _get(api_client, URL) == {"buildings": []}
