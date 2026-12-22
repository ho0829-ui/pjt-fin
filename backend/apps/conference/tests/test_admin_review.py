from __future__ import annotations

import threading
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

import pytest
from django.db import connection
from rest_framework.test import APIClient

from apps.accounts.models import UserRole
from apps.common.time import utc_now
from apps.conference.models import Submission, SubmissionStatus
from apps.conference.tests.conftest import auth_headers, guest_headers
from apps.lounge.models import Post, PostCategory

pytestmark = pytest.mark.django_db

SAMPLE_CONFIG = {"algorithm": "RR", "quantum": 2, "context_switch": 0}


def test_admin_submissions_list_auth_ordering_and_filters(
    api_client,
    make_user,
    make_experiment_type,
) -> None:
    member = make_user("mem1")
    admin = make_user("adm1", role=UserRole.ADMIN)
    exp_type = make_experiment_type("cpu_scheduler")

    # Auth / permission / method checks
    assert api_client.get("/api/v1/admin/submissions").status_code == 401
    assert api_client.get("/api/v1/admin/submissions", **guest_headers()).status_code == 401
    assert api_client.get("/api/v1/admin/submissions", **auth_headers(member)).status_code == 403
    assert (
        api_client.post(
            "/api/v1/admin/submissions", data={}, format="json", **auth_headers(admin)
        ).status_code
        == 405
    )

    # Create reviewing (2), accepted (2), rejected (1), draft (1)
    rev1 = Submission.objects.create(
        user=member,
        title="오래된 검토 1",
        abstract="초록 1",
        type=exp_type,
        config=SAMPLE_CONFIG,
        status=SubmissionStatus.REVIEWING,
    )
    rev2 = Submission.objects.create(
        user=member,
        title="최신 검토 2",
        abstract="초록 2",
        type=exp_type,
        config=SAMPLE_CONFIG,
        status=SubmissionStatus.REVIEWING,
    )
    acc1 = Submission.objects.create(
        user=member,
        title="채택 1",
        abstract="초록",
        type=exp_type,
        config=SAMPLE_CONFIG,
        status=SubmissionStatus.ACCEPTED,
    )
    acc2 = Submission.objects.create(
        user=member,
        title="채택 2",
        abstract="초록",
        type=exp_type,
        config=SAMPLE_CONFIG,
        status=SubmissionStatus.ACCEPTED,
    )
    rej1 = Submission.objects.create(
        user=member,
        title="반려 1",
        abstract="초록",
        type=exp_type,
        config=SAMPLE_CONFIG,
        status=SubmissionStatus.REJECTED,
        review_note="보완 필요",
    )
    Submission.objects.create(
        user=member,
        title="초안",
        abstract="초록",
        type=exp_type,
        config=SAMPLE_CONFIG,
        status=SubmissionStatus.DRAFT,
    )

    # Default status=reviewing -> oldest first (rev1, rev2) with cursor
    default_res = api_client.get("/api/v1/admin/submissions", **auth_headers(admin))
    assert default_res.status_code == 200
    assert [it["id"] for it in default_res.json()["data"]["submissions"]] == [rev1.id, rev2.id]

    # Empty ?status= must match default reviewing oldest-first ordering
    empty_status_res = api_client.get("/api/v1/admin/submissions?status=", **auth_headers(admin))
    assert empty_status_res.status_code == 200
    assert [it["id"] for it in empty_status_res.json()["data"]["submissions"]] == [
        rev1.id,
        rev2.id,
    ]

    p1 = api_client.get("/api/v1/admin/submissions?limit=1", **auth_headers(admin))
    assert p1.status_code == 200
    assert [it["id"] for it in p1.json()["data"]["submissions"]] == [rev1.id]
    c1 = p1.json()["meta"]["next_cursor"]
    assert c1 is not None

    p2 = api_client.get(f"/api/v1/admin/submissions?limit=1&cursor={c1}", **auth_headers(admin))
    assert p2.status_code == 200
    assert [it["id"] for it in p2.json()["data"]["submissions"]] == [rev2.id]
    assert p2.json()["meta"]["next_cursor"] is None

    # status=accepted -> newest first (acc2, acc1)
    res_acc = api_client.get("/api/v1/admin/submissions?status=accepted", **auth_headers(admin))
    assert res_acc.status_code == 200
    assert [it["id"] for it in res_acc.json()["data"]["submissions"]] == [acc2.id, acc1.id]

    # status=rejected -> rej1
    res_rej = api_client.get("/api/v1/admin/submissions?status=rejected", **auth_headers(admin))
    assert res_rej.status_code == 200
    assert [it["id"] for it in res_rej.json()["data"]["submissions"]] == [rej1.id]

    # Invalid status query -> 400
    assert (
        api_client.get("/api/v1/admin/submissions?status=draft", **auth_headers(admin)).status_code
        == 400
    )
    assert (
        api_client.get("/api/v1/admin/submissions?status=bogus", **auth_headers(admin)).status_code
        == 400
    )


def test_admin_review_accept_creates_discussion_post_and_prevents_double_accept(
    api_client,
    make_user,
    make_experiment_type,
) -> None:
    member = make_user("subowner")
    admin = make_user("adm2", role=UserRole.ADMIN)
    exp_type = make_experiment_type("cpu_scheduler")

    long_title = "가" * 100
    sub = Submission.objects.create(
        user=member,
        title=long_title,
        abstract="호위 효과와 라운드 로빈 비교 초록입니다.",
        type=exp_type,
        config=SAMPLE_CONFIG,
        status=SubmissionStatus.REVIEWING,
    )

    # Auth / permission / 404 / 405
    assert (
        api_client.patch(
            f"/api/v1/admin/submissions/{sub.id}",
            data={"status": "accepted"},
            format="json",
        ).status_code
        == 401
    )
    assert (
        api_client.patch(
            f"/api/v1/admin/submissions/{sub.id}",
            data={"status": "accepted"},
            format="json",
            **guest_headers(),
        ).status_code
        == 401
    )
    assert (
        api_client.patch(
            f"/api/v1/admin/submissions/{sub.id}",
            data={"status": "accepted"},
            format="json",
            **auth_headers(member),
        ).status_code
        == 403
    )
    assert (
        api_client.patch(
            "/api/v1/admin/submissions/999999",
            data={"status": "accepted"},
            format="json",
            **auth_headers(admin),
        ).status_code
        == 404
    )
    assert (
        api_client.get(f"/api/v1/admin/submissions/{sub.id}", **auth_headers(admin)).status_code
        == 405
    )

    # Accept -> 200 + 1 lounge Post linked
    res = api_client.patch(
        f"/api/v1/admin/submissions/{sub.id}",
        data={"status": "accepted", "review_note": "명확한 실험 구성입니다."},
        format="json",
        **auth_headers(admin),
    )
    assert res.status_code == 200
    data = res.json()["data"]
    assert data["status"] == SubmissionStatus.ACCEPTED
    assert data["review_note"] == "명확한 실험 구성입니다."
    assert data["post_id"] is not None

    post = Post.objects.get(pk=data["post_id"])
    assert post.user_id == member.id
    assert post.category == PostCategory.CONFERENCE
    assert post.title == f"[학회] {long_title}"[:100]
    assert post.body == f"{sub.abstract}\n\n[학회장에서 보기](/conference/{sub.id})"

    # Double accept -> 409 INVALID_STATE, still only 1 Post
    res_dup = api_client.patch(
        f"/api/v1/admin/submissions/{sub.id}",
        data={"status": "accepted"},
        format="json",
        **auth_headers(admin),
    )
    assert res_dup.status_code == 409
    assert res_dup.json()["error"]["code"] == "INVALID_STATE"
    assert Post.objects.filter(category=PostCategory.CONFERENCE).count() == 1


def test_admin_review_reject_validation_and_non_reviewing_conflict(
    api_client,
    make_user,
    make_experiment_type,
) -> None:
    member = make_user("rejowner")
    admin = make_user("adm3", role=UserRole.ADMIN)
    exp_type = make_experiment_type("cpu_scheduler")

    sub = Submission.objects.create(
        user=member,
        title="반려 테스트",
        abstract="초록",
        type=exp_type,
        config=SAMPLE_CONFIG,
        status=SubmissionStatus.REVIEWING,
    )
    draft = Submission.objects.create(
        user=member,
        title="초안 테스트",
        abstract="초록",
        type=exp_type,
        config=SAMPLE_CONFIG,
        status=SubmissionStatus.DRAFT,
    )

    # Rejected without note or whitespace-only note -> 400
    for bad_note in ("", "   \n\t  "):
        res_bad = api_client.patch(
            f"/api/v1/admin/submissions/{sub.id}",
            data={"status": "rejected", "review_note": bad_note},
            format="json",
            **auth_headers(admin),
        )
        assert res_bad.status_code == 400
        assert "review_note" in res_bad.json()["error"]["details"]

    # Review note > 1000 chars -> 400
    res_long = api_client.patch(
        f"/api/v1/admin/submissions/{sub.id}",
        data={"status": "rejected", "review_note": "사" * 1001},
        format="json",
        **auth_headers(admin),
    )
    assert res_long.status_code == 400
    assert "review_note" in res_long.json()["error"]["details"]

    # Invalid decision status -> 400
    res_status = api_client.patch(
        f"/api/v1/admin/submissions/{sub.id}",
        data={"status": "reviewing", "review_note": "x"},
        format="json",
        **auth_headers(admin),
    )
    assert res_status.status_code == 400
    assert "status" in res_status.json()["error"]["details"]

    # Draft cannot be reviewed -> 409 INVALID_STATE
    res_draft = api_client.patch(
        f"/api/v1/admin/submissions/{draft.id}",
        data={"status": "accepted"},
        format="json",
        **auth_headers(admin),
    )
    assert res_draft.status_code == 409
    assert res_draft.json()["error"]["code"] == "INVALID_STATE"

    # Valid rejection -> 200, no Post created
    res_ok = api_client.patch(
        f"/api/v1/admin/submissions/{sub.id}",
        data={"status": "rejected", "review_note": "관찰 포인트를 보강해 주세요."},
        format="json",
        **auth_headers(admin),
    )
    assert res_ok.status_code == 200
    assert res_ok.json()["data"]["status"] == SubmissionStatus.REJECTED
    assert res_ok.json()["data"]["review_note"] == "관찰 포인트를 보강해 주세요."
    assert res_ok.json()["data"]["post_id"] is None
    assert Post.objects.count() == 0


def test_admin_accept_rolls_back_when_discussion_post_creation_fails(
    api_client,
    make_user,
    make_experiment_type,
) -> None:
    member = make_user("rbowner")
    admin = make_user("adm4", role=UserRole.ADMIN)
    exp_type = make_experiment_type("cpu_scheduler")

    sub = Submission.objects.create(
        user=member,
        title="롤백 테스트",
        abstract="초록",
        type=exp_type,
        config=SAMPLE_CONFIG,
        status=SubmissionStatus.REVIEWING,
    )

    with patch(
        "apps.conference.services.create_discussion_post",
        side_effect=RuntimeError("lounge write failure"),
    ):
        res = api_client.patch(
            f"/api/v1/admin/submissions/{sub.id}",
            data={"status": "accepted", "review_note": "승인 시도"},
            format="json",
            **auth_headers(admin),
        )
    assert res.status_code == 500
    assert res.json()["error"]["code"] == "INTERNAL_ERROR"

    sub.refresh_from_db()
    assert sub.status == SubmissionStatus.REVIEWING
    assert sub.review_note == ""
    assert sub.post_id is None
    assert Post.objects.count() == 0


def test_admin_review_expected_updated_at_optimistic_concurrency(
    api_client,
    make_user,
    make_experiment_type,
) -> None:
    member = make_user("verowner")
    admin = make_user("admver", role=UserRole.ADMIN)
    exp_type = make_experiment_type("cpu_scheduler")

    # 1. Matching serialized updated_at (microsecond exact) -> 200
    sub_match = Submission.objects.create(
        user=member,
        title="버전 일치 제출",
        abstract="초록",
        type=exp_type,
        config=SAMPLE_CONFIG,
        status=SubmissionStatus.REVIEWING,
    )
    list_res = api_client.get("/api/v1/admin/submissions", **auth_headers(admin))
    assert list_res.status_code == 200
    serialized_ts = list_res.json()["data"]["submissions"][0]["updated_at"]

    res_ok = api_client.patch(
        f"/api/v1/admin/submissions/{sub_match.id}",
        data={"status": "accepted", "expected_updated_at": serialized_ts},
        format="json",
        **auth_headers(admin),
    )
    assert res_ok.status_code == 200
    assert res_ok.json()["data"]["status"] == SubmissionStatus.ACCEPTED

    # 2. Author PATCHes after admin read -> stale expected_updated_at -> 409, unchanged
    sub_stale = Submission.objects.create(
        user=member,
        title="초기 제목",
        abstract="초기 초록",
        type=exp_type,
        config=SAMPLE_CONFIG,
        status=SubmissionStatus.REVIEWING,
    )
    detail_before = api_client.get(
        f"/api/v1/submissions/{sub_stale.id}", **auth_headers(admin)
    ).json()["data"]
    stale_ts = detail_before["updated_at"]

    patch_res = api_client.patch(
        f"/api/v1/submissions/{sub_stale.id}",
        data={"title": "작성자가 바꾼 제목"},
        format="json",
        **auth_headers(member),
    )
    assert patch_res.status_code == 200
    latest_ts = patch_res.json()["data"]["updated_at"]
    assert latest_ts != stale_ts

    posts_before = Post.objects.count()
    res_conflict = api_client.patch(
        f"/api/v1/admin/submissions/{sub_stale.id}",
        data={"status": "accepted", "expected_updated_at": stale_ts},
        format="json",
        **auth_headers(admin),
    )
    assert res_conflict.status_code == 409
    err = res_conflict.json()["error"]
    assert err["code"] == "INVALID_STATE"
    assert err["message"] == "검수하는 동안 내용이 바뀌었어요. 다시 확인해 주세요."
    assert err["details"] == {"updated_at": latest_ts}

    sub_stale.refresh_from_db()
    assert sub_stale.status == SubmissionStatus.REVIEWING
    assert sub_stale.post_id is None
    assert Post.objects.count() == posts_before

    # 3. Omitting expected_updated_at -> 200
    res_no_ver = api_client.patch(
        f"/api/v1/admin/submissions/{sub_stale.id}",
        data={"status": "accepted"},
        format="json",
        **auth_headers(admin),
    )
    assert res_no_ver.status_code == 200
    assert res_no_ver.json()["data"]["status"] == SubmissionStatus.ACCEPTED


def test_admin_review_blocks_accept_for_withdrawn_author_but_allows_reject(
    api_client,
    make_user,
    make_experiment_type,
) -> None:
    admin = make_user("admwd", role=UserRole.ADMIN)
    exp_type = make_experiment_type("cpu_scheduler")

    inactive_author = make_user("wdinact", is_active=False)
    deleted_author = make_user("wddel", deleted=True)

    for author in (inactive_author, deleted_author):
        sub = Submission.objects.create(
            user=author,
            title="탈퇴 작성자 제출물",
            abstract="초록",
            type=exp_type,
            config=SAMPLE_CONFIG,
            status=SubmissionStatus.REVIEWING,
        )
        res_acc = api_client.patch(
            f"/api/v1/admin/submissions/{sub.id}",
            data={"status": "accepted"},
            format="json",
            **auth_headers(admin),
        )
        assert res_acc.status_code == 409
        err = res_acc.json()["error"]
        assert err["code"] == "INVALID_STATE"
        assert err["message"] == "탈퇴한 사용자의 제출물은 채택할 수 없어요."
        sub.refresh_from_db()
        assert sub.status == SubmissionStatus.REVIEWING
        assert sub.post_id is None
        assert Post.objects.count() == 0

        res_rej = api_client.patch(
            f"/api/v1/admin/submissions/{sub.id}",
            data={"status": "rejected", "review_note": "작성자 탈퇴로 반려합니다."},
            format="json",
            **auth_headers(admin),
        )
        assert res_rej.status_code == 200
        assert res_rej.json()["data"]["status"] == SubmissionStatus.REJECTED
        assert Post.objects.count() == 0


def test_soft_deleted_discussion_post_returns_null_post_id_without_extra_queries(
    api_client,
    make_user,
    make_experiment_type,
    django_assert_num_queries,
) -> None:
    member = make_user("postdel")
    admin = make_user("admpost", role=UserRole.ADMIN)
    exp_type = make_experiment_type("cpu_scheduler")

    sub_deleted_post = Submission.objects.create(
        user=member,
        title="삭제될 토론 글 제출물",
        abstract="초록 1",
        type=exp_type,
        config=SAMPLE_CONFIG,
        status=SubmissionStatus.REVIEWING,
    )
    sub_live_post = Submission.objects.create(
        user=member,
        title="유지될 토론 글 제출물",
        abstract="초록 2",
        type=exp_type,
        config=SAMPLE_CONFIG,
        status=SubmissionStatus.REVIEWING,
    )

    r1 = api_client.patch(
        f"/api/v1/admin/submissions/{sub_deleted_post.id}",
        data={"status": "accepted"},
        format="json",
        **auth_headers(admin),
    )
    r2 = api_client.patch(
        f"/api/v1/admin/submissions/{sub_live_post.id}",
        data={"status": "accepted"},
        format="json",
        **auth_headers(admin),
    )
    assert r1.status_code == 200 and r2.status_code == 200
    deleted_post_id = r1.json()["data"]["post_id"]
    live_post_id = r2.json()["data"]["post_id"]

    # Soft-delete the first discussion post
    Post.objects.filter(pk=deleted_post_id).update(deleted_at=utc_now())

    # 1. Detail endpoint -> null for soft-deleted post, live id for live post
    d_del = api_client.get(f"/api/v1/submissions/{sub_deleted_post.id}")
    assert d_del.status_code == 200
    assert d_del.json()["data"]["post_id"] is None

    d_live = api_client.get(f"/api/v1/submissions/{sub_live_post.id}")
    assert d_live.status_code == 200
    assert d_live.json()["data"]["post_id"] == live_post_id

    # 2. /me/submissions -> 2 queries (auth + select_related("post"))
    with django_assert_num_queries(2):
        my_res = api_client.get("/api/v1/me/submissions", **auth_headers(member))
    assert my_res.status_code == 200
    by_id_me = {it["id"]: it["post_id"] for it in my_res.json()["data"]["submissions"]}
    assert by_id_me[sub_deleted_post.id] is None
    assert by_id_me[sub_live_post.id] == live_post_id

    # 3. /admin/submissions?status=accepted -> 2 queries (auth + select_related("user", "post"))
    with django_assert_num_queries(2):
        adm_res = api_client.get("/api/v1/admin/submissions?status=accepted", **auth_headers(admin))
    assert adm_res.status_code == 200
    by_id_adm = {it["id"]: it["post_id"] for it in adm_res.json()["data"]["submissions"]}
    assert by_id_adm[sub_deleted_post.id] is None
    assert by_id_adm[sub_live_post.id] == live_post_id


@pytest.mark.django_db(transaction=True)
def test_admin_concurrent_double_accept_creates_single_post(
    make_user,
    make_experiment_type,
) -> None:
    member = make_user("concsub")
    admin = make_user("admcnc", role=UserRole.ADMIN)
    exp_type = make_experiment_type("cpu_scheduler")

    sub = Submission.objects.create(
        user=member,
        title="동시 이중 채택 테스트",
        abstract="초록",
        type=exp_type,
        config=SAMPLE_CONFIG,
        status=SubmissionStatus.REVIEWING,
    )
    headers = auth_headers(admin)
    barrier = threading.Barrier(2)

    def _accept() -> int:
        try:
            client = APIClient()
            barrier.wait(timeout=5)
            res = client.patch(
                f"/api/v1/admin/submissions/{sub.id}",
                data={"status": "accepted"},
                format="json",
                **headers,
            )
            return res.status_code
        finally:
            connection.close()

    with ThreadPoolExecutor(max_workers=2) as pool:
        f1 = pool.submit(_accept)
        f2 = pool.submit(_accept)
        statuses = sorted([f1.result(), f2.result()])

    assert statuses == [200, 409]
    sub.refresh_from_db()
    assert sub.status == SubmissionStatus.ACCEPTED
    assert sub.post_id is not None
    assert Post.objects.filter(category=PostCategory.CONFERENCE).count() == 1
