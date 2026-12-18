from __future__ import annotations

import secrets
from typing import Any
from unittest import mock

import pytest
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.accounts.tokens import issue_access_token
from apps.campus.models import Building, BuildingKind, BuildingStatus
from apps.labs.models import (
    Experiment,
    ExperimentStatus,
    ExperimentType,
    ExperimentTypeKey,
)
from apps.quizzes.models import (
    ExperimentProgress,
    ProgressStatus,
    Question,
    QuestionKind,
    QuestionSource,
    QuizAttempt,
)


def _auth_headers(user: User) -> dict[str, str]:
    token, _ = issue_access_token(user)
    return {"HTTP_AUTHORIZATION": f"Bearer {token}"}


def _seed_quiz_suite() -> dict[str, Any]:
    building = Building.objects.create(
        slug="os",
        kind=BuildingKind.LAB,
        name="운영체제 연구동",
        status=BuildingStatus.OPEN,
        map_slot="lab-1",
        theme="engine_room",
        color="#F28C38",
        sort_order=1,
    )
    exp_type = ExperimentType.objects.create(
        key=ExperimentTypeKey.CPU_SCHEDULER,
        name="CPU 스케줄러",
        config_schema={"type": "object"},
        version=1,
    )
    pub_exp = Experiment.objects.create(
        slug="cpu-scheduling",
        building=building,
        type=exp_type,
        title="CPU 스케줄링 실험실",
        difficulty=2,
        status=ExperimentStatus.PUBLISHED,
    )
    draft_exp = Experiment.objects.create(
        slug="draft-exp",
        building=building,
        type=exp_type,
        title="초안 실험",
        difficulty=1,
        status=ExperimentStatus.DRAFT,
    )

    q1 = Question.objects.create(
        experiment=pub_exp,
        key="q1",
        kind=QuestionKind.PREDICT,
        body="RR과 SJF 중 평균 대기 시간이 더 짧은 것은?",
        choices=["RR", "SJF", "같다"],
        answer="RR",
        hints=["힌트 1단계", "힌트 2단계", "힌트 3단계"],
        explanation="호위 효과 때문에 RR이 더 짧아요.",
        misconception="m-sjf",
        source=QuestionSource.CONTENT,
        verified=True,
    )
    q2 = Question.objects.create(
        experiment=pub_exp,
        key="q2",
        kind=QuestionKind.CHOICE,
        body="선점형 알고리즘은?",
        choices=["FCFS", "SJF", "SRTF"],
        answer="SRTF",
        hints=["선점 1", "선점 2", "선점 3"],
        explanation="SRTF는 남은 시간이 짧은 작업으로 선점해요.",
        misconception=None,
        source=QuestionSource.CONTENT,
        verified=True,
    )
    q3 = Question.objects.create(
        experiment=pub_exp,
        key="q3",
        kind=QuestionKind.OX,
        body="RR은 타임 퀀텀을 사용한다.",
        choices=None,
        answer=True,
        hints=["OX 1", "OX 2", "OX 3"],
        explanation="RR은 고정 타임 퀀텀을 사용합니다.",
        misconception="m-rr",
        source=QuestionSource.CONTENT,
        verified=True,
    )
    q_unverified = Question.objects.create(
        experiment=pub_exp,
        key="q4-unverified",
        kind=QuestionKind.OX,
        body="미검증 문제",
        answer=True,
        hints=["h1", "h2", "h3"],
        source=QuestionSource.CONTENT,
        verified=False,
    )
    q_draft_exp = Question.objects.create(
        experiment=draft_exp,
        key="q1",
        kind=QuestionKind.OX,
        body="초안 실험 문제",
        answer=True,
        hints=["h1", "h2", "h3"],
        source=QuestionSource.CONTENT,
        verified=True,
    )
    return {
        "exp": pub_exp,
        "q1": q1,
        "q2": q2,
        "q3": q3,
        "q_unverified": q_unverified,
        "q_draft_exp": q_draft_exp,
    }


def _create_user(
    *,
    email: str,
    nickname: str,
    verified: bool = True,
) -> User:
    user = User.objects.create_user(
        email=email,
        password=secrets.token_urlsafe(12),
        nickname=nickname,
    )
    if verified:
        user.email_verified_at = timezone.now()
        user.save(update_fields=["email_verified_at", "updated_at"])
    return user


@pytest.mark.django_db
def test_attempt_grading_validation_and_404_405_415() -> None:
    suite = _seed_quiz_suite()
    user = _create_user(email="grader@example.com", nickname="grader", verified=False)
    headers = _auth_headers(user)
    client = APIClient()

    q1: Question = suite["q1"]
    q3: Question = suite["q3"]

    # Wrong predict answer -> exposes misconception + correct answer + explanation
    res_wrong = client.post(
        f"/api/v1/questions/{q1.id}/attempts",
        {"answer": "SJF", "context": "experiment", "hint_level": 1, "elapsed_ms": 4200},
        format="json",
        **headers,
    )
    assert res_wrong.status_code == 200
    d_wrong = res_wrong.json()["data"]
    assert d_wrong["saved"] is True
    assert d_wrong["attempt_id"] is not None
    assert d_wrong["is_correct"] is False
    assert d_wrong["answer"] == "RR"
    assert d_wrong["explanation"] == "호위 효과 때문에 RR이 더 짧아요."
    assert d_wrong["misconception"] == "m-sjf"

    # Correct OX answer -> misconception is None
    res_ox = client.post(
        f"/api/v1/questions/{q3.id}/attempts",
        {"answer": True, "context": "experiment", "hint_level": 0},
        format="json",
        **headers,
    )
    assert res_ox.status_code == 200
    assert res_ox.json()["data"]["is_correct"] is True
    assert res_ox.json()["data"]["answer"] is True
    assert res_ox.json()["data"]["misconception"] is None

    # Out-of-choices answer -> 400
    res_oob = client.post(
        f"/api/v1/questions/{q1.id}/attempts",
        {"answer": "NOT_A_CHOICE", "context": "experiment", "hint_level": 0},
        format="json",
        **headers,
    )
    assert res_oob.status_code == 400
    assert res_oob.json()["error"]["code"] == "VALIDATION_FAILED"
    assert "answer" in res_oob.json()["error"]["details"]

    # OX with string instead of bool -> 400
    res_ox_bad = client.post(
        f"/api/v1/questions/{q3.id}/attempts",
        {"answer": "O", "context": "experiment", "hint_level": 0},
        format="json",
        **headers,
    )
    assert res_ox_bad.status_code == 400
    assert "answer" in res_ox_bad.json()["error"]["details"]

    # hint_level out of range (4) and bool -> 400
    for bad_payload in (
        {"answer": "RR", "context": "experiment", "hint_level": 4},
        {"answer": "RR", "context": "experiment", "hint_level": True},
        {"answer": "RR", "context": "experiment", "hint_level": 0, "elapsed_ms": -1},
        {"answer": "RR", "context": "invalid", "hint_level": 0},
    ):
        res_bad = client.post(
            f"/api/v1/questions/{q1.id}/attempts",
            bad_payload,
            format="json",
            **headers,
        )
        assert res_bad.status_code == 400
        assert res_bad.json()["error"]["code"] == "VALIDATION_FAILED"

    # Unverified question, draft experiment question, and missing question -> 404
    assert (
        client.post(
            f"/api/v1/questions/{suite['q_unverified'].id}/attempts",
            {"answer": True},
            format="json",
            **headers,
        ).status_code
        == 404
    )
    assert (
        client.post(
            f"/api/v1/questions/{suite['q_draft_exp'].id}/attempts",
            {"answer": True},
            format="json",
            **headers,
        ).status_code
        == 404
    )
    assert (
        client.post(
            "/api/v1/questions/999999/attempts",
            {"answer": "RR"},
            format="json",
            **headers,
        ).status_code
        == 404
    )

    # Guest token -> 401
    guest_tok = secrets.token_hex(24)
    res_guest = client.post(
        f"/api/v1/questions/{q1.id}/attempts",
        {"answer": "RR"},
        format="json",
        HTTP_AUTHORIZATION=f"Bearer {guest_tok}",
    )
    assert res_guest.status_code == 401
    assert res_guest.json()["error"]["code"] == "AUTH_REQUIRED"

    # Method restriction 405 & wrong Content-Type 415
    assert client.get(f"/api/v1/questions/{q1.id}/attempts", **headers).status_code == 405
    res_415 = client.post(
        f"/api/v1/questions/{q1.id}/attempts",
        data="answer=RR",
        content_type="text/plain",
        **headers,
    )
    assert res_415.status_code == 415
    assert res_415.json()["error"]["code"] == "VALIDATION_FAILED"


@pytest.mark.django_db
def test_logged_in_best_score_distinct_questions_and_review_context_isolation() -> None:
    suite = _seed_quiz_suite()
    user = _create_user(email="scorer@example.com", nickname="scorer", verified=False)
    headers = _auth_headers(user)
    client = APIClient()

    exp: Experiment = suite["exp"]
    q1: Question = suite["q1"]
    q2: Question = suite["q2"]
    q3: Question = suite["q3"]

    # 1st correct on q1 -> 1/3 = 33
    r1 = client.post(
        f"/api/v1/questions/{q1.id}/attempts",
        {"answer": "RR", "context": "experiment", "hint_level": 0},
        format="json",
        **headers,
    )
    assert r1.status_code == 200
    prog = ExperimentProgress.objects.get(user=user, experiment=exp)
    assert prog.status == ProgressStatus.IN_PROGRESS
    assert prog.attempts == 1
    assert prog.best_score == 33

    # 2nd correct on SAME q1 -> distinct numerator stays 1 (still 33), attempts increments to 2
    r2 = client.post(
        f"/api/v1/questions/{q1.id}/attempts",
        {"answer": "RR", "context": "experiment", "hint_level": 0},
        format="json",
        **headers,
    )
    assert r2.status_code == 200
    prog.refresh_from_db()
    assert prog.attempts == 2
    assert prog.best_score == 33

    # Correct on q2 -> 2/3 = 67
    r3 = client.post(
        f"/api/v1/questions/{q2.id}/attempts",
        {"answer": "SRTF", "context": "experiment", "hint_level": 2},
        format="json",
        **headers,
    )
    assert r3.status_code == 200
    prog.refresh_from_db()
    assert prog.attempts == 3
    assert prog.best_score == 67

    # Correct on q3 with context=review -> MUST NOT change best_score or attempts!
    r_review = client.post(
        f"/api/v1/questions/{q3.id}/attempts",
        {"answer": True, "context": "review", "hint_level": 0},
        format="json",
        **headers,
    )
    assert r_review.status_code == 200
    assert r_review.json()["data"]["saved"] is True
    prog.refresh_from_db()
    assert prog.attempts == 3
    assert prog.best_score == 67
    assert QuizAttempt.objects.filter(user=user).count() == 4


@pytest.mark.django_db
def test_best_score_numerator_excludes_review_correct_attempts_after_experiment_recalc() -> None:
    suite = _seed_quiz_suite()
    user = _create_user(email="scorectx@example.com", nickname="scorectx", verified=False)
    headers = _auth_headers(user)
    client = APIClient()

    exp: Experiment = suite["exp"]
    q1: Question = suite["q1"]
    q2: Question = suite["q2"]
    q3: Question = suite["q3"]

    assert (
        client.post(
            f"/api/v1/questions/{q1.id}/attempts",
            {"answer": "RR", "context": "experiment", "hint_level": 0},
            format="json",
            **headers,
        ).status_code
        == 200
    )
    assert (
        client.post(
            f"/api/v1/questions/{q2.id}/attempts",
            {"answer": "SRTF", "context": "experiment", "hint_level": 0},
            format="json",
            **headers,
        ).status_code
        == 200
    )
    prog = ExperimentProgress.objects.get(user=user, experiment=exp)
    assert prog.best_score == 67

    # Answer q3 correctly in review context (must NOT count in experiment best_score numerator)
    assert (
        client.post(
            f"/api/v1/questions/{q3.id}/attempts",
            {"answer": True, "context": "review", "hint_level": 0},
            format="json",
            **headers,
        ).status_code
        == 200
    )

    # Trigger recalculation by submitting a WRONG experiment attempt for q3
    res_wrong = client.post(
        f"/api/v1/questions/{q3.id}/attempts",
        {"answer": False, "context": "experiment", "hint_level": 0},
        format="json",
        **headers,
    )
    assert res_wrong.status_code == 200
    assert res_wrong.json()["data"]["is_correct"] is False

    prog.refresh_from_db()
    assert prog.attempts == 3
    # Would become 100 if the numerator omitted context=AttemptContext.EXPERIMENT
    assert prog.best_score == 67


@pytest.mark.django_db
def test_advisor_task_published_only_for_email_verified_users_on_commit(
    django_capture_on_commit_callbacks: Any,
) -> None:
    suite = _seed_quiz_suite()
    q1: Question = suite["q1"]
    verified_user = _create_user(email="ver@example.com", nickname="verusr", verified=True)
    unverified_user = _create_user(email="unver@example.com", nickname="unverusr", verified=False)
    client = APIClient()

    with mock.patch("celery.canvas.Signature.apply_async", autospec=True) as mock_apply_async:
        with django_capture_on_commit_callbacks(execute=True) as callbacks:
            res_unver = client.post(
                f"/api/v1/questions/{q1.id}/attempts",
                {"answer": "SJF", "context": "experiment", "hint_level": 1},
                format="json",
                **_auth_headers(unverified_user),
            )
        assert res_unver.status_code == 200
        assert callbacks == []
        mock_apply_async.assert_not_called()

        with django_capture_on_commit_callbacks(execute=True) as callbacks:
            res_ver = client.post(
                f"/api/v1/questions/{q1.id}/attempts",
                {"answer": "SJF", "context": "experiment", "hint_level": 1},
                format="json",
                **_auth_headers(verified_user),
            )
            mock_apply_async.assert_not_called()
        assert res_ver.status_code == 200
        attempt_id = res_ver.json()["data"]["attempt_id"]
        assert len(callbacks) == 1
        mock_apply_async.assert_called_once()
        call_args = mock_apply_async.call_args
        assert call_args.args[0].task == "advisor.run_for_attempt"
        assert call_args.kwargs["args"] == (attempt_id,)


@pytest.mark.django_db
def test_anonymous_attempt_not_saved_and_rate_limited_on_31st_request(settings: Any) -> None:
    settings.QUIZ_ANON_RATE_LIMIT_PER_MIN = 30
    suite = _seed_quiz_suite()
    q1: Question = suite["q1"]
    client = APIClient()
    remote_ip = "203.0.113.10"

    with mock.patch("celery.canvas.Signature.apply_async", autospec=True) as mock_apply_async:
        for idx in range(30):
            res = client.post(
                f"/api/v1/questions/{q1.id}/attempts",
                {"answer": "RR", "context": "experiment", "hint_level": 0},
                format="json",
                REMOTE_ADDR=remote_ip,
            )
            assert res.status_code == 200
            data = res.json()["data"]
            assert data["saved"] is False
            assert data["attempt_id"] is None
            assert data["is_correct"] is True
            assert res["X-RateLimit-Remaining"] == str(29 - idx)

        res_31 = client.post(
            f"/api/v1/questions/{q1.id}/attempts",
            {"answer": "RR", "context": "experiment", "hint_level": 0},
            format="json",
            REMOTE_ADDR=remote_ip,
        )
        assert res_31.status_code == 429
        assert res_31.json()["error"]["code"] == "RATE_LIMITED"
        assert int(res_31["Retry-After"]) >= 1
        assert res_31["X-RateLimit-Remaining"] == "0"
        mock_apply_async.assert_not_called()

    assert QuizAttempt.objects.count() == 0
    assert ExperimentProgress.objects.count() == 0


@pytest.mark.django_db
def test_hints_levels_1_to_3_out_of_range_400_and_anon_rate_limit(settings: Any) -> None:
    settings.QUIZ_ANON_RATE_LIMIT_PER_MIN = 30
    suite = _seed_quiz_suite()
    q1: Question = suite["q1"]
    user = _create_user(email="hintusr@example.com", nickname="hintusr", verified=False)
    headers = _auth_headers(user)
    client = APIClient()

    # Logged-in user fetches hints 1..3
    for lvl, expected_next in ((1, True), (2, True), (3, False)):
        res = client.get(f"/api/v1/questions/{q1.id}/hints/{lvl}", **headers)
        assert res.status_code == 200
        data = res.json()["data"]
        assert data == {
            "question_id": q1.id,
            "level": lvl,
            "hint": f"힌트 {lvl}단계",
            "max_level": 3,
            "has_next": expected_next,
        }

    # Out of range 0 and 4 -> 400 VALIDATION_FAILED
    for bad_level in (0, 4):
        res_bad = client.get(f"/api/v1/questions/{q1.id}/hints/{bad_level}", **headers)
        assert res_bad.status_code == 400
        assert res_bad.json()["error"]["code"] == "VALIDATION_FAILED"
        assert "level" in res_bad.json()["error"]["details"]

    # Unverified / draft / missing -> 404
    assert (
        client.get(f"/api/v1/questions/{suite['q_unverified'].id}/hints/1", **headers).status_code
        == 404
    )
    assert (
        client.get(f"/api/v1/questions/{suite['q_draft_exp'].id}/hints/1", **headers).status_code
        == 404
    )
    assert client.get("/api/v1/questions/999999/hints/1", **headers).status_code == 404

    # Method restriction 405
    assert (
        client.post(f"/api/v1/questions/{q1.id}/hints/1", {}, format="json", **headers).status_code
        == 405
    )

    # Anonymous rate limit on hints (31st request -> 429)
    remote_ip = "203.0.113.20"
    for idx in range(30):
        res = client.get(f"/api/v1/questions/{q1.id}/hints/1", REMOTE_ADDR=remote_ip)
        assert res.status_code == 200
        assert res["X-RateLimit-Remaining"] == str(29 - idx)

    res_31 = client.get(f"/api/v1/questions/{q1.id}/hints/1", REMOTE_ADDR=remote_ip)
    assert res_31.status_code == 429
    assert res_31.json()["error"]["code"] == "RATE_LIMITED"
    assert int(res_31["Retry-After"]) >= 1

    # No DB writes occurred for hints (D37)
    assert QuizAttempt.objects.count() == 0
    assert ExperimentProgress.objects.count() == 0
