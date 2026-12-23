from __future__ import annotations

import json

import pytest

from apps.accounts.models import UserRole
from apps.conference.models import Submission, SubmissionLike, SubmissionStatus
from apps.conference.services import validate_submission_config
from apps.conference.tests.conftest import auth_headers, guest_headers

pytestmark = pytest.mark.django_db

VALID_CPU_CONFIG = {
    "algorithm": "RR",
    "quantum": 2,
    "context_switch": 0,
    "processes": [
        {"id": "P1", "arrival": 0, "burst": 5},
        {"id": "P2", "arrival": 1, "burst": 3},
    ],
}


def test_create_submission_success_and_validation_errors(
    api_client,
    make_user,
    make_experiment_type,
) -> None:
    user = make_user("submiter1")
    make_experiment_type("cpu_scheduler")

    # 1. Valid submission -> 201 reviewing
    res = api_client.post(
        "/api/v1/submissions",
        data={
            "title": "호위 효과 비교",
            "abstract": "FCFS와 RR의 평균 대기 시간을 비교합니다.",
            "type_key": "cpu_scheduler",
            "config": VALID_CPU_CONFIG,
        },
        format="json",
        **auth_headers(user),
    )
    assert res.status_code == 201
    body = res.json()["data"]
    assert body["title"] == "호위 효과 비교"
    assert body["type_key"] == "cpu_scheduler"
    assert body["status"] == SubmissionStatus.REVIEWING
    assert body["review_note"] == ""
    assert body["post_id"] is None
    assert body["like_count"] == 0
    assert body["liked_by_me"] is False
    assert body["author"] == {"nickname": "submiter1"}

    # 2. Schema violation -> 400 details.config
    bad_schema = api_client.post(
        "/api/v1/submissions",
        data={
            "title": "잘못된 알고리즘",
            "abstract": "스키마 위반 테스트",
            "type_key": "cpu_scheduler",
            "config": {"algorithm": "UNKNOWN_ALGO", "quantum": 999},
        },
        format="json",
        **auth_headers(user),
    )
    assert bad_schema.status_code == 400
    err = bad_schema.json()["error"]
    assert err["code"] == "VALIDATION_FAILED"
    assert isinstance(err["details"]["config"], list)
    assert len(err["details"]["config"]) >= 1

    # 3. Disallowed type_key (panel / unknown) -> 400 details.type_key
    for bad_type in ("panel", "cache_toggle", "nonexistent"):
        res_type = api_client.post(
            "/api/v1/submissions",
            data={
                "title": "비허용 타입",
                "abstract": "초록",
                "type_key": bad_type,
                "config": {},
            },
            format="json",
            **auth_headers(user),
        )
        assert res_type.status_code == 400
        assert "type_key" in res_type.json()["error"]["details"]

    # 4. Non-dict config -> 400 details.config
    for bad_cfg in ([1, 2, 3], "not-a-dict", 123, None):
        res_cfg = api_client.post(
            "/api/v1/submissions",
            data={
                "title": "배열 설정",
                "abstract": "초록",
                "type_key": "cpu_scheduler",
                "config": bad_cfg,
            },
            format="json",
            **auth_headers(user),
        )
        assert res_cfg.status_code == 400
        assert "config" in res_cfg.json()["error"]["details"]

    # 5. Missing ExperimentType row or empty config_schema -> 400 specific message
    res_missing = api_client.post(
        "/api/v1/submissions",
        data={
            "title": "행 없음",
            "abstract": "초록",
            "type_key": "hash_table",
            "config": {"capacity": 8},
        },
        format="json",
        **auth_headers(user),
    )
    assert res_missing.status_code == 400
    assert res_missing.json()["error"]["details"]["type_key"] == [
        "이 실험 타입은 아직 제출할 수 없어요."
    ]

    make_experiment_type("hash_table", schema={})
    res_empty_schema = api_client.post(
        "/api/v1/submissions",
        data={
            "title": "빈 스키마",
            "abstract": "초록",
            "type_key": "hash_table",
            "config": {"capacity": 8},
        },
        format="json",
        **auth_headers(user),
    )
    assert res_empty_schema.status_code == 400
    assert res_empty_schema.json()["error"]["details"]["type_key"] == [
        "이 실험 타입은 아직 제출할 수 없어요."
    ]


def test_create_submission_config_size_limit_4097_bytes(
    api_client,
    make_user,
    make_experiment_type,
) -> None:
    user = make_user("sizetester")
    make_experiment_type(
        "cpu_scheduler",
        schema={"type": "object", "properties": {"blob": {"type": "string"}}},
    )

    # Construct exact 4,096-byte and 4,097-byte JSON payloads
    prefix_overhead = len(
        json.dumps({"blob": ""}, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    )
    exact_ok = {"blob": "a" * (4096 - prefix_overhead)}
    assert (
        len(json.dumps(exact_ok, ensure_ascii=False, separators=(",", ":")).encode("utf-8")) == 4096
    )

    too_big = {"blob": "a" * (4097 - prefix_overhead)}
    assert (
        len(json.dumps(too_big, ensure_ascii=False, separators=(",", ":")).encode("utf-8")) == 4097
    )

    ok_res = api_client.post(
        "/api/v1/submissions",
        data={
            "title": "딱 4096바이트",
            "abstract": "경계값 통과",
            "type_key": "cpu_scheduler",
            "config": exact_ok,
        },
        format="json",
        **auth_headers(user),
    )
    assert ok_res.status_code == 201

    big_res = api_client.post(
        "/api/v1/submissions",
        data={
            "title": "4097바이트 초과",
            "abstract": "경계값 초과",
            "type_key": "cpu_scheduler",
            "config": too_big,
        },
        format="json",
        **auth_headers(user),
    )
    assert big_res.status_code == 400
    assert "config" in big_res.json()["error"]["details"]


@pytest.mark.parametrize(
    "config", [{"url": "a\ud800"}, {"a\ud800": 1}, {"list": [{"x": "\udfff"}]}, {"url": "a\x00"}]
)
def test_unstorable_text_in_config_is_400(
    api_client, make_user, make_experiment_type, config: dict
) -> None:
    user = make_user("unicode1")
    make_experiment_type("url_journey", schema={"type": "object"})
    submission = Submission.objects.create(
        user=user,
        title="원래 제목",
        abstract="초록",
        type_id="url_journey",
        config={},
        status=SubmissionStatus.REVIEWING,
    )
    payload = {"title": "제목", "abstract": "초록", "type_key": "url_journey", "config": config}
    # JSON 본문에는 짝 없는 서로게이트가 `\\ud800`처럼 이스케이프돼 들어온다
    body = json.dumps(payload)
    created = api_client.post(
        "/api/v1/submissions", body, content_type="application/json", **auth_headers(user)
    )
    updated = api_client.patch(
        f"/api/v1/submissions/{submission.id}",
        body,
        content_type="application/json",
        **auth_headers(user),
    )
    for res in (created, updated):
        assert res.status_code == 400
        assert res.json()["error"]["code"] == "VALIDATION_FAILED"
        assert list(res.json()["error"]["details"]) == ["config"]
    assert Submission.objects.count() == 1


def test_escaped_nul_written_as_text_is_accepted(make_experiment_type) -> None:
    make_experiment_type("url_journey", schema={"type": "object"})
    validate_submission_config(type_key="url_journey", config={"url": r"a\u0000", "b": "\\"})


def test_create_submission_auth_method_media_and_rate_limit(
    api_client,
    make_user,
    make_experiment_type,
) -> None:
    user = make_user("ratelimit1")
    make_experiment_type("cpu_scheduler")

    # Unauthenticated -> 401
    res_anon = api_client.post(
        "/api/v1/submissions",
        data={
            "title": "비로그인",
            "abstract": "초록",
            "type_key": "cpu_scheduler",
            "config": VALID_CPU_CONFIG,
        },
        format="json",
    )
    assert res_anon.status_code == 401

    # Guest token -> 401
    res_guest = api_client.post(
        "/api/v1/submissions",
        data={
            "title": "게스트",
            "abstract": "초록",
            "type_key": "cpu_scheduler",
            "config": VALID_CPU_CONFIG,
        },
        format="json",
        **guest_headers(),
    )
    assert res_guest.status_code == 401

    # Non-JSON -> 415
    res_415 = api_client.post(
        "/api/v1/submissions",
        data="title=abc",
        content_type="text/plain",
        **auth_headers(user),
    )
    assert res_415.status_code == 415

    # Disallowed method -> 405
    res_405 = api_client.put("/api/v1/submissions", data={}, format="json", **auth_headers(user))
    assert res_405.status_code == 405

    # Rate limit: 10 allowed, 11th -> 429
    for idx in range(10):
        res = api_client.post(
            "/api/v1/submissions",
            data={
                "title": f"제출 {idx}",
                "abstract": "초록",
                "type_key": "cpu_scheduler",
                "config": VALID_CPU_CONFIG,
            },
            format="json",
            **auth_headers(user),
        )
        assert res.status_code == 201

    res_11 = api_client.post(
        "/api/v1/submissions",
        data={
            "title": "11번째 제출",
            "abstract": "초록",
            "type_key": "cpu_scheduler",
            "config": VALID_CPU_CONFIG,
        },
        format="json",
        **auth_headers(user),
    )
    assert res_11.status_code == 429
    assert res_11.json()["error"]["code"] == "RATE_LIMITED"


def test_submission_detail_visibility_and_review_note_privacy(
    api_client,
    make_user,
    make_experiment_type,
) -> None:
    author = make_user("author1")
    other = make_user("other1")
    admin = make_user("admin1", role=UserRole.ADMIN)
    exp_type = make_experiment_type("cpu_scheduler")

    reviewing_sub = Submission.objects.create(
        user=author,
        title="검토 중",
        abstract="검토 중 초록 전체 내용",
        type=exp_type,
        config=VALID_CPU_CONFIG,
        status=SubmissionStatus.REVIEWING,
        review_note="내부 메모",
    )
    accepted_sub = Submission.objects.create(
        user=author,
        title="채택됨",
        abstract="채택 초록 전체 내용",
        type=exp_type,
        config=VALID_CPU_CONFIG,
        status=SubmissionStatus.ACCEPTED,
        review_note="잘 구성되었습니다.",
    )

    # Non-accepted: anonymous & other -> 404, author & admin -> 200 with review_note
    assert api_client.get(f"/api/v1/submissions/{reviewing_sub.id}").status_code == 404
    assert (
        api_client.get(f"/api/v1/submissions/{reviewing_sub.id}", **auth_headers(other)).status_code
        == 404
    )
    res_owner = api_client.get(f"/api/v1/submissions/{reviewing_sub.id}", **auth_headers(author))
    assert res_owner.status_code == 200
    assert res_owner.json()["data"]["review_note"] == "내부 메모"

    res_admin = api_client.get(f"/api/v1/submissions/{reviewing_sub.id}", **auth_headers(admin))
    assert res_admin.status_code == 200
    assert res_admin.json()["data"]["review_note"] == "내부 메모"

    # Accepted: anonymous & other -> 200 WITHOUT review_note; author & admin -> 200 WITH review_note
    SubmissionLike.objects.create(submission=accepted_sub, user=other)

    res_pub = api_client.get(f"/api/v1/submissions/{accepted_sub.id}")
    assert res_pub.status_code == 200
    assert "review_note" not in res_pub.json()["data"]
    assert res_pub.json()["data"]["liked_by_me"] is False
    assert res_pub.json()["data"]["abstract"] == "채택 초록 전체 내용"
    assert res_pub.json()["data"]["config"] == VALID_CPU_CONFIG

    res_other = api_client.get(f"/api/v1/submissions/{accepted_sub.id}", **auth_headers(other))
    assert res_other.status_code == 200
    assert "review_note" not in res_other.json()["data"]
    assert res_other.json()["data"]["liked_by_me"] is True

    res_acc_owner = api_client.get(f"/api/v1/submissions/{accepted_sub.id}", **auth_headers(author))
    assert res_acc_owner.status_code == 200
    assert res_acc_owner.json()["data"]["review_note"] == "잘 구성되었습니다."
    assert res_acc_owner.json()["data"]["liked_by_me"] is False

    res_acc_admin = api_client.get(f"/api/v1/submissions/{accepted_sub.id}", **auth_headers(admin))
    assert res_acc_admin.status_code == 200
    assert res_acc_admin.json()["data"]["review_note"] == "잘 구성되었습니다."

    # Guest token on detail -> 401
    assert (
        api_client.get(f"/api/v1/submissions/{accepted_sub.id}", **guest_headers()).status_code
        == 401
    )

    # Withdrawn author (both is_active=False and deleted_at) -> 404 public, 200 admin (author=None)
    for withdrawn in (make_user("gone1", is_active=False), make_user("gone2", deleted=True)):
        gone_sub = Submission.objects.create(
            user=withdrawn,
            title="탈퇴자 제출물",
            abstract="초록",
            type=exp_type,
            config=VALID_CPU_CONFIG,
            status=SubmissionStatus.ACCEPTED,
        )
        assert api_client.get(f"/api/v1/submissions/{gone_sub.id}").status_code == 404
        res_gone_admin = api_client.get(f"/api/v1/submissions/{gone_sub.id}", **auth_headers(admin))
        assert res_gone_admin.status_code == 200
        assert res_gone_admin.json()["data"]["author"] is None


def test_patch_and_delete_submission_status_and_owner_rules(
    api_client,
    make_user,
    make_experiment_type,
) -> None:
    author = make_user("editor1")
    other = make_user("stranger1")
    exp_type = make_experiment_type("cpu_scheduler")

    rejected_sub = Submission.objects.create(
        user=author,
        title="반려된 제출",
        abstract="초록",
        type=exp_type,
        config=VALID_CPU_CONFIG,
        status=SubmissionStatus.REJECTED,
        review_note="설명을 보완해 주세요.",
    )
    accepted_sub = Submission.objects.create(
        user=author,
        title="채택된 제출",
        abstract="초록",
        type=exp_type,
        config=VALID_CPU_CONFIG,
        status=SubmissionStatus.ACCEPTED,
    )
    draft_sub = Submission.objects.create(
        user=author,
        title="초안 제출",
        abstract="초록",
        type=exp_type,
        config=VALID_CPU_CONFIG,
        status=SubmissionStatus.DRAFT,
    )

    # Non-owner PATCH/DELETE -> 404
    assert (
        api_client.patch(
            f"/api/v1/submissions/{rejected_sub.id}",
            data={"title": "탈취 시도"},
            format="json",
            **auth_headers(other),
        ).status_code
        == 404
    )
    assert (
        api_client.delete(
            f"/api/v1/submissions/{rejected_sub.id}",
            **auth_headers(other),
        ).status_code
        == 404
    )

    # Unauthenticated PATCH/DELETE -> 401
    assert (
        api_client.patch(
            f"/api/v1/submissions/{rejected_sub.id}",
            data={"title": "비로그인"},
            format="json",
        ).status_code
        == 401
    )
    assert api_client.delete(f"/api/v1/submissions/{rejected_sub.id}").status_code == 401

    # Accepted / Draft PATCH & DELETE -> 409 INVALID_STATE
    for locked_sub in (accepted_sub, draft_sub):
        res_patch = api_client.patch(
            f"/api/v1/submissions/{locked_sub.id}",
            data={"title": "수정 불가"},
            format="json",
            **auth_headers(author),
        )
        assert res_patch.status_code == 409
        assert res_patch.json()["error"]["code"] == "INVALID_STATE"

        res_del = api_client.delete(
            f"/api/v1/submissions/{locked_sub.id}",
            **auth_headers(author),
        )
        assert res_del.status_code == 409
        assert res_del.json()["error"]["code"] == "INVALID_STATE"

    # Empty PATCH payload -> 400
    res_empty = api_client.patch(
        f"/api/v1/submissions/{rejected_sub.id}",
        data={},
        format="json",
        **auth_headers(author),
    )
    assert res_empty.status_code == 400

    # Schema-violating config PATCH -> 400 and DB unchanged (status/review_note/config preserved)
    res_bad_cfg = api_client.patch(
        f"/api/v1/submissions/{rejected_sub.id}",
        data={"config": {"algorithm": "INVALID_ALGO", "quantum": 999}},
        format="json",
        **auth_headers(author),
    )
    assert res_bad_cfg.status_code == 400
    assert "config" in res_bad_cfg.json()["error"]["details"]
    rejected_sub.refresh_from_db()
    assert rejected_sub.status == SubmissionStatus.REJECTED
    assert rejected_sub.review_note == "설명을 보완해 주세요."
    assert rejected_sub.config == VALID_CPU_CONFIG

    # Changing only type_key to an incompatible schema -> 400 and DB unchanged
    make_experiment_type("hash_table")
    res_bad_type_change = api_client.patch(
        f"/api/v1/submissions/{rejected_sub.id}",
        data={"type_key": "hash_table"},
        format="json",
        **auth_headers(author),
    )
    assert res_bad_type_change.status_code == 400
    assert "config" in res_bad_type_change.json()["error"]["details"]
    rejected_sub.refresh_from_db()
    assert rejected_sub.type_id == "cpu_scheduler"
    assert rejected_sub.status == SubmissionStatus.REJECTED
    assert rejected_sub.review_note == "설명을 보완해 주세요."
    assert rejected_sub.config == VALID_CPU_CONFIG

    # Rejected PATCH -> transitions back to reviewing and clears review_note
    res_ok = api_client.patch(
        f"/api/v1/submissions/{rejected_sub.id}",
        data={"title": "보완된 제목", "config": {**VALID_CPU_CONFIG, "quantum": 4}},
        format="json",
        **auth_headers(author),
    )
    assert res_ok.status_code == 200
    data = res_ok.json()["data"]
    assert data["title"] == "보완된 제목"
    assert data["config"]["quantum"] == 4
    assert data["status"] == SubmissionStatus.REVIEWING
    assert data["review_note"] == ""

    # Delete reviewing submission -> 204
    res_del_ok = api_client.delete(
        f"/api/v1/submissions/{rejected_sub.id}",
        **auth_headers(author),
    )
    assert res_del_ok.status_code == 204
    assert not Submission.objects.filter(pk=rejected_sub.id).exists()


def test_my_submissions_list_and_cursor(
    api_client,
    make_user,
    make_experiment_type,
) -> None:
    author = make_user("mylist1")
    other = make_user("mylist2")
    exp_type = make_experiment_type("cpu_scheduler")

    assert api_client.get("/api/v1/me/submissions").status_code == 401
    assert api_client.get("/api/v1/me/submissions", **guest_headers()).status_code == 401
    assert (
        api_client.post(
            "/api/v1/me/submissions", data={}, format="json", **auth_headers(author)
        ).status_code
        == 405
    )

    Submission.objects.create(
        user=other,
        title="남의 제출물",
        abstract="초록",
        type=exp_type,
        config=VALID_CPU_CONFIG,
        status=SubmissionStatus.ACCEPTED,
    )
    s1 = Submission.objects.create(
        user=author,
        title="내 반려 제출",
        abstract="A" * 150,
        type=exp_type,
        config=VALID_CPU_CONFIG,
        status=SubmissionStatus.REJECTED,
        review_note="반려 사유",
    )
    s2 = Submission.objects.create(
        user=author,
        title="내 검토 제출",
        abstract="검토 초록",
        type=exp_type,
        config=VALID_CPU_CONFIG,
        status=SubmissionStatus.REVIEWING,
    )
    s3 = Submission.objects.create(
        user=author,
        title="내 채택 제출",
        abstract="채택 초록",
        type=exp_type,
        config=VALID_CPU_CONFIG,
        status=SubmissionStatus.ACCEPTED,
    )

    page1 = api_client.get("/api/v1/me/submissions?limit=2", **auth_headers(author))
    assert page1.status_code == 200
    body1 = page1.json()
    items1 = body1["data"]["submissions"]
    assert [it["id"] for it in items1] == [s3.id, s2.id]
    cursor = body1["meta"]["next_cursor"]
    assert cursor is not None

    page2 = api_client.get(
        f"/api/v1/me/submissions?limit=2&cursor={cursor}", **auth_headers(author)
    )
    assert page2.status_code == 200
    body2 = page2.json()
    items2 = body2["data"]["submissions"]
    assert [it["id"] for it in items2] == [s1.id]
    assert items2[0]["review_note"] == "반려 사유"
    assert len(items2[0]["abstract"]) == 120
    assert body2["meta"]["next_cursor"] is None
