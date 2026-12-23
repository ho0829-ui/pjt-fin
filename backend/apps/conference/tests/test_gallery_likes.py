from __future__ import annotations

import threading
from concurrent.futures import ThreadPoolExecutor

import pytest
from django.db import connection
from rest_framework.test import APIClient

from apps.conference.models import Submission, SubmissionLike, SubmissionStatus
from apps.conference.tests.conftest import auth_headers, guest_headers

pytestmark = pytest.mark.django_db

SAMPLE_CONFIG = {"algorithm": "FCFS", "quantum": 2, "context_switch": 0}


def test_gallery_filters_sorting_cursor_liked_by_me_and_withdrawn_hidden(
    api_client,
    make_user,
    make_experiment_type,
    django_assert_num_queries,
) -> None:
    alice = make_user("galalice")
    bob = make_user("galbob")
    inactive_user = make_user("galinact", is_active=False)
    deleted_user = make_user("galdel", deleted=True)

    cpu_type = make_experiment_type("cpu_scheduler")
    hash_type = make_experiment_type("hash_table")

    # Non-accepted or withdrawn -> must be hidden
    Submission.objects.create(
        user=alice,
        title="검토 중 숨김",
        abstract="초록",
        type=cpu_type,
        config=SAMPLE_CONFIG,
        status=SubmissionStatus.REVIEWING,
    )
    Submission.objects.create(
        user=alice,
        title="반려 숨김",
        abstract="초록",
        type=cpu_type,
        config=SAMPLE_CONFIG,
        status=SubmissionStatus.REJECTED,
    )
    Submission.objects.create(
        user=inactive_user,
        title="비활성 사용자 숨김",
        abstract="초록",
        type=cpu_type,
        config=SAMPLE_CONFIG,
        status=SubmissionStatus.ACCEPTED,
    )
    Submission.objects.create(
        user=deleted_user,
        title="탈퇴 사용자 숨김",
        abstract="초록",
        type=cpu_type,
        config=SAMPLE_CONFIG,
        status=SubmissionStatus.ACCEPTED,
    )

    s1 = Submission.objects.create(
        user=alice,
        title="첫 번째 채택",
        abstract="X" * 160,
        type=cpu_type,
        config=SAMPLE_CONFIG,
        status=SubmissionStatus.ACCEPTED,
        like_count=5,
    )
    s2 = Submission.objects.create(
        user=bob,
        title="두 번째 채택",
        abstract="해시 실험 초록",
        type=hash_type,
        config={"capacity": 8},
        status=SubmissionStatus.ACCEPTED,
        like_count=5,
    )
    s3 = Submission.objects.create(
        user=alice,
        title="세 번째 채택",
        abstract="최신 채택 초록",
        type=cpu_type,
        config=SAMPLE_CONFIG,
        status=SubmissionStatus.ACCEPTED,
        like_count=1,
    )
    SubmissionLike.objects.create(submission=s1, user=bob)

    # 1. Anonymous default sort=latest -> s3, s2, s1; liked_by_me=False; excerpt=120
    res_anon = api_client.get("/api/v1/submissions")
    assert res_anon.status_code == 200
    items = res_anon.json()["data"]["submissions"]
    assert [it["id"] for it in items] == [s3.id, s2.id, s1.id]
    assert all(it["liked_by_me"] is False for it in items)
    assert len(items[2]["abstract"]) == 120

    # 2. Authenticated sort=likes (-like_count, -id) -> s2(5), s1(5), s3(1); Exists without N+1
    # Queries: 1 auth user load + 1 annotated submissions query = 2 queries total.
    with django_assert_num_queries(2):
        res_likes = api_client.get("/api/v1/submissions?sort=likes", **auth_headers(bob))
    assert res_likes.status_code == 200
    likes_items = res_likes.json()["data"]["submissions"]
    assert [it["id"] for it in likes_items] == [s2.id, s1.id, s3.id]
    assert [it["liked_by_me"] for it in likes_items] == [False, True, False]

    # 3. Cursor pagination with sort=likes across tied like_count=5
    p1 = api_client.get("/api/v1/submissions?sort=likes&limit=1")
    assert p1.status_code == 200
    assert [it["id"] for it in p1.json()["data"]["submissions"]] == [s2.id]
    c1 = p1.json()["meta"]["next_cursor"]
    assert c1 is not None

    p2 = api_client.get(f"/api/v1/submissions?sort=likes&limit=1&cursor={c1}")
    assert p2.status_code == 200
    assert [it["id"] for it in p2.json()["data"]["submissions"]] == [s1.id]
    c2 = p2.json()["meta"]["next_cursor"]
    assert c2 is not None

    p3 = api_client.get(f"/api/v1/submissions?sort=likes&limit=1&cursor={c2}")
    assert p3.status_code == 200
    assert [it["id"] for it in p3.json()["data"]["submissions"]] == [s3.id]
    assert p3.json()["meta"]["next_cursor"] is None

    # 4. type_key filter
    res_hash = api_client.get("/api/v1/submissions?type_key=hash_table")
    assert res_hash.status_code == 200
    assert [it["id"] for it in res_hash.json()["data"]["submissions"]] == [s2.id]

    # 5. Invalid query params -> 400
    assert api_client.get("/api/v1/submissions?sort=popular").status_code == 400
    assert api_client.get("/api/v1/submissions?type_key=panel").status_code == 400
    assert api_client.get("/api/v1/submissions?type_key=unknown").status_code == 400
    assert api_client.get("/api/v1/submissions?cursor=!!!bad!!!").status_code == 400

    # 6. Guest token -> 401
    assert api_client.get("/api/v1/submissions", **guest_headers()).status_code == 401


def test_submission_like_and_unlike_idempotency_and_errors(
    api_client,
    make_user,
    make_experiment_type,
) -> None:
    author = make_user("likeauthor")
    liker = make_user("liker1")
    withdrawn_inactive = make_user("likein", is_active=False)
    withdrawn_deleted = make_user("likewd", deleted=True)
    exp_type = make_experiment_type("cpu_scheduler")

    accepted = Submission.objects.create(
        user=author,
        title="채택 제출물",
        abstract="초록",
        type=exp_type,
        config=SAMPLE_CONFIG,
        status=SubmissionStatus.ACCEPTED,
    )
    reviewing = Submission.objects.create(
        user=author,
        title="검토 제출물",
        abstract="초록",
        type=exp_type,
        config=SAMPLE_CONFIG,
        status=SubmissionStatus.REVIEWING,
    )
    gone_inact_sub = Submission.objects.create(
        user=withdrawn_inactive,
        title="비활성 탈퇴자 제출물",
        abstract="초록",
        type=exp_type,
        config=SAMPLE_CONFIG,
        status=SubmissionStatus.ACCEPTED,
    )
    gone_del_sub = Submission.objects.create(
        user=withdrawn_deleted,
        title="삭제 탈퇴자 제출물",
        abstract="초록",
        type=exp_type,
        config=SAMPLE_CONFIG,
        status=SubmissionStatus.ACCEPTED,
    )

    # Auth / Guest / Method
    assert api_client.post(f"/api/v1/submissions/{accepted.id}/like").status_code == 401
    assert api_client.delete(f"/api/v1/submissions/{accepted.id}/like").status_code == 401
    assert (
        api_client.post(f"/api/v1/submissions/{accepted.id}/like", **guest_headers()).status_code
        == 401
    )
    assert (
        api_client.get(f"/api/v1/submissions/{accepted.id}/like", **auth_headers(liker)).status_code
        == 405
    )

    # Unaccepted / missing / withdrawn (both is_active=False & deleted_at) -> 404 on POST & DELETE
    for bad_id in (reviewing.id, gone_inact_sub.id, gone_del_sub.id, 999_999):
        assert (
            api_client.post(f"/api/v1/submissions/{bad_id}/like", **auth_headers(liker)).status_code
            == 404
        )
        assert (
            api_client.delete(
                f"/api/v1/submissions/{bad_id}/like", **auth_headers(liker)
            ).status_code
            == 404
        )

    # First like -> 201, repeat -> 200
    r1 = api_client.post(f"/api/v1/submissions/{accepted.id}/like", **auth_headers(liker))
    assert r1.status_code == 201
    assert r1.json()["data"] == {"liked": True, "like_count": 1}

    r2 = api_client.post(f"/api/v1/submissions/{accepted.id}/like", **auth_headers(liker))
    assert r2.status_code == 200
    assert r2.json()["data"] == {"liked": True, "like_count": 1}

    # Unlike twice -> 204 both times, floor at 0
    d1 = api_client.delete(f"/api/v1/submissions/{accepted.id}/like", **auth_headers(liker))
    assert d1.status_code == 204
    accepted.refresh_from_db()
    assert accepted.like_count == 0

    d2 = api_client.delete(f"/api/v1/submissions/{accepted.id}/like", **auth_headers(liker))
    assert d2.status_code == 204
    accepted.refresh_from_db()
    assert accepted.like_count == 0


@pytest.mark.django_db(transaction=True)
def test_submission_like_concurrent_two_threads(
    make_user,
    make_experiment_type,
) -> None:
    author = make_user("concauthor")
    user_a = make_user("conca")
    user_b = make_user("concb")
    exp_type = make_experiment_type("cpu_scheduler")

    sub_same = Submission.objects.create(
        user=author,
        title="동일 사용자 동시 좋아요",
        abstract="초록",
        type=exp_type,
        config=SAMPLE_CONFIG,
        status=SubmissionStatus.ACCEPTED,
    )
    sub_two = Submission.objects.create(
        user=author,
        title="서로 다른 사용자 동시 좋아요",
        abstract="초록",
        type=exp_type,
        config=SAMPLE_CONFIG,
        status=SubmissionStatus.ACCEPTED,
    )

    def _fire_like(submission_id: int, headers: dict[str, str], barrier: threading.Barrier) -> int:
        try:
            client = APIClient()
            barrier.wait(timeout=5)
            res = client.post(f"/api/v1/submissions/{submission_id}/like", **headers)
            return res.status_code
        finally:
            connection.close()

    # 1. Same user concurrent 2 requests -> one 201, one 200, like_count == 1
    headers_a = auth_headers(user_a)
    barrier1 = threading.Barrier(2)
    with ThreadPoolExecutor(max_workers=2) as pool:
        f1 = pool.submit(_fire_like, sub_same.id, headers_a, barrier1)
        f2 = pool.submit(_fire_like, sub_same.id, headers_a, barrier1)
        statuses1 = sorted([f1.result(), f2.result()])
    assert statuses1 == [200, 201]
    sub_same.refresh_from_db()
    assert sub_same.like_count == 1
    assert SubmissionLike.objects.filter(submission=sub_same).count() == 1

    # 2. Two distinct users concurrent requests -> both 201, like_count == 2
    headers_b = auth_headers(user_b)
    barrier2 = threading.Barrier(2)
    with ThreadPoolExecutor(max_workers=2) as pool:
        f3 = pool.submit(_fire_like, sub_two.id, headers_a, barrier2)
        f4 = pool.submit(_fire_like, sub_two.id, headers_b, barrier2)
        statuses2 = sorted([f3.result(), f4.result()])
    assert statuses2 == [201, 201]
    sub_two.refresh_from_db()
    assert sub_two.like_count == 2
    assert SubmissionLike.objects.filter(submission=sub_two).count() == 2


@pytest.mark.parametrize(
    ("abstract", "expected"),
    [
        ("## 제목\n\n**굵게** 보기 [링크](https://example.com/a)", "제목 굵게 보기 링크"),
        ("가" * 120, "가" * 120),
        ("가" * 121, "가" * 119 + "…"),
        ("**" + "가" * 118 + "** 나머지", "가" * 118 + "…"),
    ],
)
def test_list_abstract_is_plain_text_with_ellipsis_when_cut(
    api_client, make_user, make_experiment_type, abstract: str, expected: str
) -> None:
    author = make_user("excerpt1")
    submission = Submission.objects.create(
        user=author,
        title="설명 미리보기",
        abstract=abstract,
        type=make_experiment_type("cpu_scheduler"),
        config=SAMPLE_CONFIG,
        status=SubmissionStatus.ACCEPTED,
    )
    gallery = api_client.get("/api/v1/submissions")
    mine = api_client.get("/api/v1/me/submissions", **auth_headers(author))
    for res in (gallery, mine):
        assert res.json()["data"]["submissions"][0]["abstract"] == expected
    # 상세는 화면이 마크다운으로 그리므로 원문 그대로 준다
    detail = api_client.get(f"/api/v1/submissions/{submission.id}")
    assert detail.json()["data"]["abstract"] == abstract
