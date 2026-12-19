from __future__ import annotations

import pytest
from django.db import IntegrityError, transaction

from apps.conference.models import Follow, Submission, SubmissionLike, SubmissionStatus
from apps.lounge.models import Post, PostCategory

pytestmark = pytest.mark.django_db


def test_submission_defaults_and_post_set_null(make_user, make_experiment_type) -> None:
    user = make_user("alice")
    exp_type = make_experiment_type("cpu_scheduler")
    post = Post.objects.create(
        user=user,
        category=PostCategory.CONFERENCE,
        title="[학회] 테스트",
        body="본문",
    )
    sub = Submission.objects.create(
        user=user,
        title="호위 효과 실험",
        abstract="FCFS와 RR 비교",
        type=exp_type,
        config={"algorithm": "FCFS"},
        post=post,
    )
    assert sub.status == SubmissionStatus.REVIEWING
    assert sub.review_note == ""
    assert sub.like_count == 0
    assert sub.type_id == "cpu_scheduler"
    assert sub.created_at is not None
    assert sub.updated_at is not None

    post.delete()
    sub.refresh_from_db()
    assert sub.post_id is None


def test_submission_like_unique_constraint(make_user, make_experiment_type) -> None:
    user = make_user("bob")
    exp_type = make_experiment_type("cpu_scheduler")
    sub = Submission.objects.create(
        user=user,
        title="실험",
        abstract="초록",
        type=exp_type,
        config={"algorithm": "FCFS"},
        status=SubmissionStatus.ACCEPTED,
    )
    SubmissionLike.objects.create(submission=sub, user=user)
    with pytest.raises(IntegrityError), transaction.atomic():
        SubmissionLike.objects.create(submission=sub, user=user)


def test_follow_unique_and_no_self_constraints(make_user) -> None:
    alice = make_user("alice2")
    bob = make_user("bob2")

    with pytest.raises(IntegrityError), transaction.atomic():
        Follow.objects.create(follower=alice, following=alice)

    Follow.objects.create(follower=alice, following=bob)
    with pytest.raises(IntegrityError), transaction.atomic():
        Follow.objects.create(follower=alice, following=bob)
