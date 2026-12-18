from __future__ import annotations

from typing import Any

import pytest
from django.test import override_settings
from rest_framework.test import APIClient

from apps.common.time import utc_now
from apps.lounge import services
from apps.lounge.models import Post, PostCategory
from apps.lounge.tests.conftest import auth

pytestmark = pytest.mark.django_db

STATE = {"type": "cpu_scheduler", "config": {"algorithm": "RR", "quantum": 2}, "t": 7}


def _create(client: APIClient, user: Any, **overrides: Any) -> Any:
    body = {"category": "question", "title": "RR 퀀텀 질문", "body": "왜 느려지나요?"}
    body.update(overrides)
    return client.post("/api/v1/posts", body, format="json", **auth(user))


def test_create_and_get_post(api_client: APIClient, make_user: Any) -> None:
    user = make_user("writer")
    res = _create(api_client, user, simulator_state=STATE)
    assert res.status_code == 201, res.json()
    data = res.json()["data"]
    assert data["author"] == {"nickname": "writer"}
    assert data["simulator_state"] == STATE
    assert data["is_mine"] is True
    assert data["liked_by_me"] is False
    assert res["X-RateLimit-Remaining"] == "9"

    detail = api_client.get(f"/api/v1/posts/{data['id']}")
    assert detail.status_code == 200
    got = detail.json()["data"]
    assert got["view_count"] == 1
    assert got["liked_by_me"] is None
    assert got["is_mine"] is False


def test_create_requires_login_and_verified_email(api_client: APIClient, make_user: Any) -> None:
    res = api_client.post("/api/v1/posts", {"category": "free", "title": "t", "body": "b"})
    assert res.status_code == 401
    unverified = make_user(verified=False)
    res = _create(api_client, unverified)
    assert res.status_code == 403
    assert res.json()["error"]["code"] == "EMAIL_NOT_VERIFIED"


@pytest.mark.parametrize(
    ("overrides", "field"),
    [
        ({"category": "conference"}, "category"),
        ({"category": "nope"}, "category"),
        ({"title": ""}, "title"),
        ({"title": "x" * 101}, "title"),
        ({"body": "   "}, "body"),
        ({"body": "a\x00b"}, "body"),
        ({"simulator_state": {"config": {}}}, "simulator_state"),
        ({"simulator_state": {"type": "unknown"}}, "simulator_state"),
        ({"simulator_state": {"type": "panel", "step": -1}}, "simulator_state"),
        ({"simulator_state": {"type": "panel", "pad": "x" * 4100}}, "simulator_state"),
        ({"simulator_state": [1, 2]}, "simulator_state"),
    ],
)
def test_create_validation(
    api_client: APIClient, make_user: Any, overrides: dict[str, Any], field: str
) -> None:
    res = _create(api_client, make_user(), **overrides)
    assert res.status_code == 400, res.json()
    assert res.json()["error"]["code"] == "VALIDATION_FAILED"
    assert field in res.json()["error"]["details"]


@pytest.mark.parametrize(
    "bad_state",
    [
        {"type": "panel", "note": "a\x00b"},
        {"type": "panel", "a\x00b": 1},
        {"type": "panel", "config": {"x": "\x00"}},
    ],
)
def test_simulator_state_nul_rejected_on_create_and_update(
    api_client: APIClient, make_user: Any, bad_state: dict[str, Any]
) -> None:
    user = make_user()
    res = _create(api_client, user, simulator_state=bad_state)
    assert res.status_code == 400, res.json()
    err = res.json()["error"]
    assert err["code"] == "VALIDATION_FAILED"
    assert "시뮬레이터 상태에 NUL 문자를 쓸 수 없어요." in err["details"]["simulator_state"]

    post_id = _create(api_client, user).json()["data"]["id"]
    res = api_client.patch(
        f"/api/v1/posts/{post_id}",
        {"simulator_state": bad_state},
        format="json",
        **auth(user),
    )
    assert res.status_code == 400, res.json()
    err = res.json()["error"]
    assert err["code"] == "VALIDATION_FAILED"
    assert "시뮬레이터 상태에 NUL 문자를 쓸 수 없어요." in err["details"]["simulator_state"]


def test_write_rate_limit(api_client: APIClient, make_user: Any) -> None:
    user = make_user()
    with override_settings(COMMUNITY_WRITE_RATE_LIMIT_PER_MIN=2):
        assert _create(api_client, user).status_code == 201
        assert _create(api_client, user).status_code == 201
        res = _create(api_client, user)
    assert res.status_code == 429
    assert res.json()["error"]["code"] == "RATE_LIMITED"
    assert int(res["Retry-After"]) >= 1
    assert Post.objects.count() == 2


def test_list_filters_and_cursor(api_client: APIClient, make_user: Any) -> None:
    alice = make_user("Alice")
    bob = make_user("bob")
    for i in range(3):
        _create(api_client, alice, title=f"큐 질문 {i}")
    _create(api_client, bob, category="free", title="자유 잡담", body="스케줄러 이야기")
    deleted = _create(api_client, bob, title="지울 글").json()["data"]["id"]
    api_client.delete(f"/api/v1/posts/{deleted}", **auth(bob))

    res = api_client.get("/api/v1/posts", {"limit": 2})
    assert res.status_code == 200
    page1 = res.json()
    assert [p["title"] for p in page1["data"]["posts"]] == ["자유 잡담", "큐 질문 2"]
    cursor = page1["meta"]["next_cursor"]
    page2 = api_client.get("/api/v1/posts", {"limit": 2, "cursor": cursor}).json()
    assert [p["title"] for p in page2["data"]["posts"]] == ["큐 질문 1", "큐 질문 0"]
    assert page2["meta"]["next_cursor"] is None

    def titles(params: dict[str, Any], **kw: Any) -> list[str]:
        r = api_client.get("/api/v1/posts", params, **kw)
        assert r.status_code == 200, r.json()
        return [p["title"] for p in r.json()["data"]["posts"]]

    assert titles({"category": "free"}) == ["자유 잡담"]
    assert titles({"q": "스케줄러"}) == ["자유 잡담"]
    assert titles({"author": "alice"}) == ["큐 질문 2", "큐 질문 1", "큐 질문 0"]
    assert titles({"author": "nobody"}) == []
    assert titles({"author": "me"}, **auth(bob)) == ["자유 잡담"]

    assert api_client.get("/api/v1/posts", {"author": "me"}).status_code == 401
    assert api_client.get("/api/v1/posts", {"category": "x"}).status_code == 400
    assert api_client.get("/api/v1/posts", {"tag": "rr"}).status_code == 400
    assert api_client.get("/api/v1/posts", {"cursor": "!!bad"}).status_code == 400


def test_author_filter_excludes_inactive_and_deleted_users(
    api_client: APIClient, make_user: Any
) -> None:
    inactive = make_user("GhostUser")
    deleted = make_user("GoneUser")
    p_inactive = _create(api_client, inactive, title="비활성 글").json()["data"]["id"]
    p_deleted = _create(api_client, deleted, title="탈퇴 글").json()["data"]["id"]

    inactive.is_active = False
    inactive.save(update_fields=["is_active"])
    deleted.deleted_at = utc_now()
    deleted.save(update_fields=["deleted_at"])

    assert api_client.get("/api/v1/posts", {"author": "ghostuser"}).json()["data"]["posts"] == []
    assert api_client.get("/api/v1/posts", {"author": "goneuser"}).json()["data"]["posts"] == []

    all_posts = {p["id"]: p for p in api_client.get("/api/v1/posts").json()["data"]["posts"]}
    assert all_posts[p_inactive]["author"] is None
    assert all_posts[p_deleted]["author"] is None


def test_list_item_shape(api_client: APIClient, make_user: Any) -> None:
    _create(api_client, make_user("shape"), body="가" * 300, simulator_state=STATE)
    item = api_client.get("/api/v1/posts").json()["data"]["posts"][0]
    assert len(item["excerpt"]) == 120
    assert item["has_simulator_state"] is True
    assert item["is_answered"] is False
    assert "body" not in item


def test_update_and_delete_permissions(api_client: APIClient, make_user: Any) -> None:
    owner = make_user()
    other = make_user()
    post_id = _create(api_client, owner).json()["data"]["id"]
    url = f"/api/v1/posts/{post_id}"

    assert api_client.patch(url, {"title": "x"}, format="json").status_code == 401
    res = api_client.patch(url, {"title": "x"}, format="json", **auth(other))
    assert res.status_code == 403
    assert api_client.patch(url, {}, format="json", **auth(owner)).status_code == 400

    res = api_client.patch(
        url, {"title": "고친 제목", "simulator_state": None}, format="json", **auth(owner)
    )
    assert res.status_code == 200
    assert res.json()["data"]["title"] == "고친 제목"

    assert api_client.delete(url, **auth(other)).status_code == 403
    assert api_client.delete(url, **auth(owner)).status_code == 204
    assert api_client.get(url).status_code == 404
    assert api_client.delete(url, **auth(owner)).status_code == 404
    assert Post.objects.get(pk=post_id).deleted_at is not None


def test_category_change_rules(api_client: APIClient, make_user: Any) -> None:
    owner = make_user()
    post_id = _create(api_client, owner).json()["data"]["id"]
    url = f"/api/v1/posts/{post_id}"
    res = api_client.patch(url, {"category": "conference"}, format="json", **auth(owner))
    assert res.status_code == 400
    assert res.json()["error"]["details"]["category"] == ["학회 토론 글로는 바꿀 수 없어요."]
    res = api_client.patch(url, {"category": "free"}, format="json", **auth(owner))
    assert res.status_code == 200
    assert res.json()["data"]["category"] == "free"

    conf = services.create_discussion_post(user=owner, title="[학회] 제출물", body="초록")
    res = api_client.patch(
        f"/api/v1/posts/{conf.pk}", {"category": "free"}, format="json", **auth(owner)
    )
    assert res.status_code == 400
    assert res.json()["error"]["details"]["category"] == [
        "학회 토론 글의 카테고리는 바꿀 수 없어요."
    ]


def test_conference_post_cannot_be_deleted_but_can_be_edited(
    api_client: APIClient, make_user: Any
) -> None:
    owner = make_user()
    other = make_user()
    conf = services.create_discussion_post(user=owner, title="[학회] 제출물", body="초록")
    url = f"/api/v1/posts/{conf.pk}"

    res = api_client.patch(url, {"title": "[학회] 수정 제목"}, format="json", **auth(owner))
    assert res.status_code == 200
    assert res.json()["data"]["title"] == "[학회] 수정 제목"

    res = api_client.delete(url, **auth(owner))
    assert res.status_code == 403
    assert res.json()["error"]["code"] == "FORBIDDEN"
    assert res.json()["error"]["message"] == "학회 토론 글은 삭제할 수 없어요."
    assert Post.objects.get(pk=conf.pk).deleted_at is None

    assert api_client.delete(url, **auth(other)).status_code == 403


def test_create_discussion_post(make_user: Any) -> None:
    user = make_user()
    post = services.create_discussion_post(user=user, title="x" * 150, body="본문")
    assert post.category == PostCategory.CONFERENCE
    assert len(post.title) == 100


def test_method_and_content_type(api_client: APIClient, make_user: Any) -> None:
    user = make_user()
    assert api_client.put("/api/v1/posts", {}, format="json", **auth(user)).status_code == 405
    res = api_client.post("/api/v1/posts", "category=free", content_type="text/plain", **auth(user))
    assert res.status_code == 415
