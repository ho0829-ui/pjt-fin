"""커밋된 커뮤니티 샘플 fixture(`backend/fixtures/community.json`, NF1304) 검증."""

from __future__ import annotations

import json
from collections import Counter
from collections.abc import Callable
from pathlib import Path
from urllib.parse import quote

import pytest
from django.core.management import call_command
from django.db.models import F, Q
from rest_framework.test import APIClient

from apps.accounts.models import User, UserRole
from apps.conference.models import Follow, Submission, SubmissionLike, SubmissionStatus
from apps.conference.services import validate_submission_config
from apps.labs.models import ExperimentType
from apps.lounge.models import Comment, Post, PostCategory, PostLike
from apps.lounge.simulator_state import validate_simulator_state

FIXTURE_PATH = Path(__file__).resolve().parents[3] / "fixtures" / "community.json"
SUBMISSION_TYPE_KEYS = ("cpu_scheduler", "url_journey", "db_index", "hash_table")
SAMPLE_EMAIL_DOMAIN = "@example.com"


@pytest.fixture
def loaded_community(make_experiment_type: Callable[..., ExperimentType]) -> None:
    # 실험 타입 행은 A의 sync_content가 채운다. 테스트에서는 저장소 스키마로 직접 만든다.
    for key in SUBMISSION_TYPE_KEYS:
        make_experiment_type(key)
    call_command("loaddata", str(FIXTURE_PATH), verbosity=0)


def _raw_fixture() -> list[dict]:
    return json.loads(FIXTURE_PATH.read_text(encoding="utf-8"))


def test_fixture_items_have_fixed_timestamps() -> None:
    items = _raw_fixture()
    for item in items:
        fields = item["fields"]
        assert fields.get("created_at"), item["model"]
        assert fields.get("updated_at"), item["model"]
    users = [it for it in items if it["model"] == "accounts.user"]
    assert all("pk" not in it for it in users)  # 사용자는 이메일 자연 키로 적재
    assert all(it["fields"]["email"].endswith(SAMPLE_EMAIL_DOMAIN) for it in users)


@pytest.mark.django_db
def test_community_fixture_loads_with_spec_counts(loaded_community: None) -> None:
    assert User.objects.count() == 10
    assert Post.objects.count() == 30
    assert Comment.objects.count() == 60
    assert Submission.objects.filter(status=SubmissionStatus.ACCEPTED).count() == 5
    assert Follow.objects.count() >= 10
    assert set(Post.objects.values_list("category", flat=True)) == set(PostCategory.values)


@pytest.mark.django_db
def test_sample_users_cannot_log_in_and_are_plain_users(loaded_community: None) -> None:
    for user in User.objects.all():
        assert not user.has_usable_password()
        assert user.role == UserRole.USER
        assert user.is_staff is False and user.is_superuser is False
        assert user.is_active and user.deleted_at is None
        assert user.email_verified_at is not None


@pytest.mark.django_db
def test_submissions_are_valid_and_linked_to_conference_posts(loaded_community: None) -> None:
    for sub in Submission.objects.select_related("post"):
        validate_submission_config(type_key=sub.type_id, config=sub.config)
        assert sub.post is not None
        assert sub.post.category == PostCategory.CONFERENCE
        assert sub.post.user_id == sub.user_id
        # 새로 채택한 글(`review_submission`)과 같은 줄로 학회장에 돌아갈 수 있어야 한다
        assert sub.post.body.endswith(f"\n\n[학회장에서 보기](/conference/{sub.pk})")
        assert sub.like_count == SubmissionLike.objects.filter(submission=sub).count()
    assert len({s.post_id for s in Submission.objects.all()}) == 5
    assert set(Submission.objects.values_list("type_id", flat=True)) == set(SUBMISSION_TYPE_KEYS)


@pytest.mark.django_db
def test_sample_posts_attach_runnable_experiments(loaded_community: None) -> None:
    posts = list(Post.objects.exclude(simulator_state=None))
    assert posts
    for post in posts:
        state = post.simulator_state
        assert validate_simulator_state(state) == []
        validate_submission_config(type_key=state["type"], config=state["config"])


def test_sample_comments_are_all_different() -> None:
    bodies = [it["fields"]["body"] for it in _raw_fixture() if it["model"] == "lounge.comment"]
    assert len(set(bodies)) == len(bodies)


@pytest.mark.django_db
def test_lounge_counters_and_relations_are_consistent(loaded_community: None) -> None:
    for post in Post.objects.all():
        assert post.comment_count == Comment.objects.filter(post=post).count()
        assert post.like_count == PostLike.objects.filter(post=post).count()
        assert not PostLike.objects.filter(post=post, user_id=post.user_id).exists()
        if post.accepted_comment_id is not None:
            accepted = post.accepted_comment
            assert post.category == PostCategory.QUESTION
            assert accepted.post_id == post.pk
            assert accepted.parent_id is None
            assert accepted.user_id != post.user_id
    for reply in Comment.objects.filter(parent__isnull=False).select_related("parent"):
        assert reply.parent.post_id == reply.post_id
        assert reply.parent.parent_id is None  # 답글은 한 단계만
    assert not Follow.objects.filter(follower_id=F("following_id")).exists()


@pytest.mark.django_db
def test_loading_twice_does_not_duplicate(loaded_community: None) -> None:
    before = Counter(
        {
            "users": User.objects.count(),
            "posts": Post.objects.count(),
            "comments": Comment.objects.count(),
            "submissions": Submission.objects.count(),
            "follows": Follow.objects.count(),
        }
    )
    call_command("loaddata", str(FIXTURE_PATH), verbosity=0)
    after = Counter(
        {
            "users": User.objects.count(),
            "posts": Post.objects.count(),
            "comments": Comment.objects.count(),
            "submissions": Submission.objects.count(),
            "follows": Follow.objects.count(),
        }
    )
    assert before == after


@pytest.mark.django_db
def test_gallery_and_profile_show_sample_data(
    loaded_community: None, api_client: APIClient
) -> None:
    res = api_client.get("/api/v1/submissions?limit=100")
    assert res.status_code == 200
    assert len(res.json()["data"]["submissions"]) == 5

    target = User.objects.filter(~Q(follower_links=None)).order_by("nickname").first()
    assert target is not None
    res_profile = api_client.get(f"/api/v1/researchers/{quote(target.nickname)}")
    assert res_profile.status_code == 200
    assert (
        res_profile.json()["data"]["followers_count"]
        == Follow.objects.filter(following=target).count()
    )
