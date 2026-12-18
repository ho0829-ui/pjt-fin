from __future__ import annotations

import threading
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from typing import Any
from unittest import mock

import pytest
from django.db import connection
from django.test import override_settings
from rest_framework.test import APIClient

from apps.lounge import services
from apps.lounge.models import Comment, Post, PostLike
from apps.lounge.tests.conftest import auth

pytestmark = pytest.mark.django_db


def _post(client: APIClient, user: Any, category: str = "question") -> int:
    res = client.post(
        "/api/v1/posts",
        {"category": category, "title": "질문", "body": "본문"},
        format="json",
        **auth(user),
    )
    assert res.status_code == 201, res.json()
    return res.json()["data"]["id"]


def _comment(client: APIClient, user: Any, post_id: int, **extra: Any) -> Any:
    return client.post(
        f"/api/v1/posts/{post_id}/comments",
        {"body": "댓글", **extra},
        format="json",
        **auth(user),
    )


def test_comment_and_reply_flow(api_client: APIClient, make_user: Any) -> None:
    owner, other = make_user(), make_user("replier")
    post_id = _post(api_client, owner)

    assert api_client.post(f"/api/v1/posts/{post_id}/comments", {"body": "x"}).status_code == 401
    top = _comment(api_client, other, post_id)
    assert top.status_code == 201
    top_id = top.json()["data"]["id"]
    reply = _comment(api_client, owner, post_id, parent_id=top_id)
    assert reply.status_code == 201
    assert reply.json()["data"]["parent_id"] == top_id

    res = _comment(api_client, owner, post_id, parent_id=reply.json()["data"]["id"])
    assert res.status_code == 400
    other_post = _post(api_client, owner)
    res = _comment(api_client, owner, other_post, parent_id=top_id)
    assert res.status_code == 400
    assert _comment(api_client, owner, 999999).status_code == 404
    assert _comment(api_client, owner, post_id, body="").status_code == 400

    assert Post.objects.get(pk=post_id).comment_count == 2
    listed = api_client.get(f"/api/v1/posts/{post_id}/comments").json()
    assert [c["id"] for c in listed["data"]["comments"]] == [top_id, reply.json()["data"]["id"]]
    assert listed["data"]["comments"][0]["author"] == {"nickname": "replier"}


def test_comment_list_pagination(api_client: APIClient, make_user: Any) -> None:
    user = make_user()
    post_id = _post(api_client, user)
    for _ in range(3):
        _comment(api_client, user, post_id)
    page = api_client.get(f"/api/v1/posts/{post_id}/comments", {"limit": 2}).json()
    assert len(page["data"]["comments"]) == 2
    nxt = api_client.get(
        f"/api/v1/posts/{post_id}/comments", {"limit": 2, "cursor": page["meta"]["next_cursor"]}
    ).json()
    assert len(nxt["data"]["comments"]) == 1
    assert api_client.get("/api/v1/posts/999999/comments").status_code == 404


def test_comment_edit_delete_and_placeholder(api_client: APIClient, make_user: Any) -> None:
    owner, other = make_user(), make_user()
    post_id = _post(api_client, owner)
    top_id = _comment(api_client, other, post_id).json()["data"]["id"]
    lone_id = _comment(api_client, other, post_id).json()["data"]["id"]
    _comment(api_client, owner, post_id, parent_id=top_id)

    url = f"/api/v1/comments/{top_id}"
    assert api_client.patch(url, {"body": "x"}, format="json", **auth(owner)).status_code == 403
    res = api_client.patch(url, {"body": "고침"}, format="json", **auth(other))
    assert res.status_code == 200
    assert res.json()["data"]["body"] == "고침"

    assert api_client.delete(url, **auth(owner)).status_code == 403
    assert api_client.delete(url, **auth(other)).status_code == 204
    assert api_client.delete(f"/api/v1/comments/{lone_id}", **auth(other)).status_code == 204
    assert api_client.delete(url, **auth(other)).status_code == 404

    comments = api_client.get(f"/api/v1/posts/{post_id}/comments").json()["data"]["comments"]
    ids = [c["id"] for c in comments]
    assert lone_id not in ids  # deleted without replies → hidden
    placeholder = comments[0]
    assert placeholder["id"] == top_id
    assert placeholder["is_deleted"] is True
    assert placeholder["body"] == ""
    assert placeholder["author"] is None
    assert Post.objects.get(pk=post_id).comment_count == 1


def test_like_idempotent(api_client: APIClient, make_user: Any) -> None:
    owner, fan = make_user(), make_user()
    post_id = _post(api_client, owner)
    url = f"/api/v1/posts/{post_id}/like"

    assert api_client.post(url).status_code == 401
    first = api_client.post(url, **auth(fan))
    assert first.status_code == 201
    assert first.json()["data"] == {"liked": True, "like_count": 1}
    again = api_client.post(url, **auth(fan))
    assert again.status_code == 200
    assert again.json()["data"]["like_count"] == 1

    detail = api_client.get(f"/api/v1/posts/{post_id}", **auth(fan)).json()["data"]
    assert detail["liked_by_me"] is True

    assert api_client.delete(url, **auth(fan)).status_code == 204
    assert api_client.delete(url, **auth(fan)).status_code == 204
    assert Post.objects.get(pk=post_id).like_count == 0
    assert api_client.post("/api/v1/posts/999999/like", **auth(fan)).status_code == 404


@pytest.mark.django_db(transaction=True)
def test_concurrent_likes_count_once(make_user: Any) -> None:
    owner, fan = make_user(), make_user()
    post = Post.objects.create(user=owner, category="free", title="t", body="b")

    def like() -> bool:
        try:
            created, _ = services.like_post(user=fan, post_id=post.pk)
            return created
        finally:
            connection.close()

    with ThreadPoolExecutor(max_workers=6) as pool:
        results = list(pool.map(lambda _: like(), range(6)))
    assert results.count(True) == 1
    assert PostLike.objects.filter(post=post).count() == 1
    assert Post.objects.get(pk=post.pk).like_count == 1


def test_accepted_comment(api_client: APIClient, make_user: Any) -> None:
    asker, helper, stranger = make_user(), make_user(), make_user()
    post_id = _post(api_client, asker)
    answer_id = _comment(api_client, helper, post_id).json()["data"]["id"]
    own_id = _comment(api_client, asker, post_id).json()["data"]["id"]
    url = f"/api/v1/posts/{post_id}/accepted-comment"

    res = api_client.put(url, {"comment_id": answer_id}, format="json", **auth(stranger))
    assert res.status_code == 403
    res = api_client.put(url, {"comment_id": own_id}, format="json", **auth(asker))
    assert res.status_code == 400
    elsewhere = _post(api_client, asker)
    other_comment = _comment(api_client, helper, elsewhere).json()["data"]["id"]
    res = api_client.put(url, {"comment_id": other_comment}, format="json", **auth(asker))
    assert res.status_code == 400

    res = api_client.put(url, {"comment_id": answer_id}, format="json", **auth(asker))
    assert res.status_code == 200
    assert res.json()["data"]["accepted_comment_id"] == answer_id
    listed = api_client.get("/api/v1/posts").json()["data"]["posts"]
    assert next(p for p in listed if p["id"] == post_id)["is_answered"] is True

    res = api_client.patch(
        f"/api/v1/posts/{post_id}", {"category": "free"}, format="json", **auth(asker)
    )
    assert res.status_code == 409

    # deleting the accepted comment clears the acceptance
    api_client.delete(f"/api/v1/comments/{answer_id}", **auth(helper))
    assert Post.objects.get(pk=post_id).accepted_comment_id is None

    second = _comment(api_client, helper, post_id).json()["data"]["id"]
    api_client.put(url, {"comment_id": second}, format="json", **auth(asker))
    assert api_client.delete(url, **auth(asker)).status_code == 204
    assert Post.objects.get(pk=post_id).accepted_comment_id is None


def test_accepted_comment_requires_question(api_client: APIClient, make_user: Any) -> None:
    owner, helper = make_user(), make_user()
    post_id = _post(api_client, owner, category="free")
    comment_id = _comment(api_client, helper, post_id).json()["data"]["id"]
    url = f"/api/v1/posts/{post_id}/accepted-comment"
    res = api_client.put(url, {"comment_id": comment_id}, format="json", **auth(owner))
    assert res.status_code == 409
    assert res.json()["error"]["code"] == "INVALID_STATE"
    assert api_client.delete(url, **auth(owner)).status_code == 409
    assert Comment.objects.filter(pk=comment_id).exists()


def _run_comment_delete_overlap(
    delete_fn: Callable[[], Any], other_fn: Callable[[], Any]
) -> dict[str, tuple[str, Any]]:
    orig_get_live_post = services.get_live_post
    orig_get_live_comment = services._get_live_comment
    t1_ready = threading.Event()
    t2_locked_post = threading.Event()
    results: dict[str, tuple[str, Any]] = {}

    def post_wrapper(post_id: int, *, for_update: bool = False) -> Post:
        if threading.current_thread().name == "T1" and for_update:
            t1_ready.set()
            assert t2_locked_post.wait(5), "T2 did not lock post in time"
            return orig_get_live_post(post_id, for_update=for_update)
        post = orig_get_live_post(post_id, for_update=for_update)
        if threading.current_thread().name == "T2" and for_update:
            t2_locked_post.set()
            assert t1_ready.wait(5), "T1 did not reach lock point in time"
        return post

    def comment_wrapper(comment_id: int, *, for_update: bool = False) -> Comment:
        comment = orig_get_live_comment(comment_id, for_update=for_update)
        if threading.current_thread().name == "T1" and for_update:
            t1_ready.set()
            assert t2_locked_post.wait(5), "T2 did not lock post in time"
        return comment

    def runner(name: str, fn: Callable[[], Any]) -> None:
        try:
            results[name] = ("ok", fn())
        except Exception as exc:  # noqa: BLE001
            results[name] = ("err", f"{type(exc).__name__}: {str(exc).splitlines()[0]}")
        finally:
            if name == "T1":
                t1_ready.set()
            else:
                t2_locked_post.set()
            connection.close()

    with (
        mock.patch.object(services, "get_live_post", side_effect=post_wrapper),
        mock.patch.object(services, "_get_live_comment", side_effect=comment_wrapper),
    ):
        threads = [
            threading.Thread(target=runner, args=("T1", delete_fn), name="T1"),
            threading.Thread(target=runner, args=("T2", other_fn), name="T2"),
        ]
        started = time.monotonic()
        for t in threads:
            t.start()
        for t in threads:
            t.join(10)
            assert not t.is_alive(), f"{t.name} timed out"
        assert time.monotonic() - started < 10
    return results


@pytest.mark.django_db(transaction=True)
def test_delete_comment_vs_accept_no_deadlock(make_user: Any) -> None:
    asker, helper = make_user(), make_user()
    post = Post.objects.create(user=asker, category="question", title="질문", body="본문")
    comment = Comment.objects.create(post=post, user=helper, body="답변")
    Post.objects.filter(pk=post.pk).update(comment_count=1)

    res = _run_comment_delete_overlap(
        lambda: services.delete_comment(user=helper, comment_id=comment.pk),
        lambda: (
            services.set_accepted_comment(
                user=asker, post_id=post.pk, comment_id=comment.pk
            ).accepted_comment_id
        ),
    )
    assert res == {"T1": ("ok", None), "T2": ("ok", comment.pk)}, res
    post.refresh_from_db()
    comment.refresh_from_db()
    assert post.accepted_comment_id is None
    assert post.comment_count == 0
    assert comment.deleted_at is not None


@pytest.mark.django_db(transaction=True)
def test_delete_comment_vs_reply_no_deadlock(make_user: Any) -> None:
    asker, helper = make_user(), make_user()
    post = Post.objects.create(user=asker, category="question", title="질문", body="본문")
    comment = Comment.objects.create(post=post, user=helper, body="부모 댓글")
    Post.objects.filter(pk=post.pk).update(comment_count=1)

    res = _run_comment_delete_overlap(
        lambda: services.delete_comment(user=helper, comment_id=comment.pk),
        lambda: (
            services.create_comment(user=asker, post_id=post.pk, body="답글", parent_id=comment.pk)[
                0
            ].pk
        ),
    )
    assert res["T1"] == ("ok", None), res
    assert res["T2"][0] == "ok" and isinstance(res["T2"][1], int), res
    reply_id = res["T2"][1]
    post.refresh_from_db()
    comment.refresh_from_db()
    assert comment.deleted_at is not None
    assert Comment.objects.filter(
        pk=reply_id, parent_id=comment.pk, deleted_at__isnull=True
    ).exists()
    assert post.comment_count == 1


def test_comment_rate_limit_not_charged_on_validation_error(
    api_client: APIClient, make_user: Any
) -> None:
    owner, commenter = make_user(), make_user()
    post_id = _post(api_client, owner)
    top_id = _comment(api_client, owner, post_id).json()["data"]["id"]
    reply_id = _comment(api_client, owner, post_id, parent_id=top_id).json()["data"]["id"]

    with override_settings(COMMUNITY_WRITE_RATE_LIMIT_PER_MIN=2):
        for bad_parent in (999999, 999998, reply_id, reply_id):
            res = _comment(api_client, commenter, post_id, parent_id=bad_parent)
            assert res.status_code == 400
        first = _comment(api_client, commenter, post_id)
        assert first.status_code == 201
        assert first["X-RateLimit-Remaining"] == "1"
        second = _comment(api_client, commenter, post_id)
        assert second.status_code == 201
        assert second["X-RateLimit-Remaining"] == "0"
        third = _comment(api_client, commenter, post_id)
        assert third.status_code == 429
        assert third.json()["error"]["code"] == "RATE_LIMITED"
