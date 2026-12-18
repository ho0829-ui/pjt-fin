from __future__ import annotations

from typing import Any
from unittest import mock

import pytest
from django.db import OperationalError
from rest_framework.test import APIClient

from apps.common.redis import get_redis, rkey
from apps.lounge import services
from apps.lounge.models import Post
from apps.lounge.tasks import flush_view_counts_task

pytestmark = pytest.mark.django_db


def _make_post(make_user: Any) -> Post:
    return Post.objects.create(user=make_user(), category="free", title="t", body="b")


def test_view_counter_then_flush(api_client: APIClient, make_user: Any) -> None:
    post = _make_post(make_user)
    for expected in (1, 2, 3):
        data = api_client.get(f"/api/v1/posts/{post.pk}").json()["data"]
        assert data["view_count"] == expected

    redis = get_redis()
    assert int(redis.get(rkey("views", "post", post.pk))) == 3
    assert redis.sismember(rkey("views", "dirty"), post.pk)

    assert services.flush_view_counts() == 3
    post.refresh_from_db()
    assert post.view_count == 3
    assert redis.get(rkey("views", "post", post.pk)) is None
    assert redis.scard(rkey("views", "dirty")) == 0

    # idempotent: nothing pending → nothing applied twice
    assert services.flush_view_counts() == 0
    post.refresh_from_db()
    assert post.view_count == 3

    data = api_client.get(f"/api/v1/posts/{post.pk}").json()["data"]
    assert data["view_count"] == 4


def test_detail_get_uses_record_view_without_extra_pending_lookup(
    api_client: APIClient, make_user: Any
) -> None:
    post = _make_post(make_user)
    with mock.patch.object(
        services, "pending_views", side_effect=AssertionError("unexpected redis round-trip")
    ):
        res = api_client.get(f"/api/v1/posts/{post.pk}")
    assert res.status_code == 200
    assert res.json()["data"]["view_count"] == 1


def test_flush_batches(make_user: Any) -> None:
    posts = [_make_post(make_user) for _ in range(5)]
    for p in posts:
        services.record_view(p.pk)
        services.record_view(p.pk)
    assert services.flush_view_counts(batch_size=2) == 10
    assert sorted(Post.objects.values_list("view_count", flat=True)) == [2] * 5


def test_flush_db_failure_restores_counts(make_user: Any) -> None:
    post = _make_post(make_user)
    services.record_view(post.pk)
    services.record_view(post.pk)

    with (
        mock.patch.object(Post.objects, "filter", side_effect=OperationalError("db down")),
        pytest.raises(OperationalError),
    ):
        services.flush_view_counts()

    redis = get_redis()
    assert int(redis.get(rkey("views", "post", post.pk))) == 2
    assert redis.sismember(rkey("views", "dirty"), post.pk)
    assert services.flush_view_counts() == 2
    post.refresh_from_db()
    assert post.view_count == 2


def test_task_defers_transient_errors(make_user: Any) -> None:
    with mock.patch(
        "apps.lounge.services.flush_view_counts", side_effect=OperationalError("db down")
    ):
        assert flush_view_counts_task.apply().get() == 0


def test_view_count_survives_redis_outage(api_client: APIClient, make_user: Any) -> None:
    import redis as redis_lib

    post = _make_post(make_user)
    broken = mock.MagicMock()
    broken.pipeline.side_effect = redis_lib.exceptions.ConnectionError("down")
    broken.get.side_effect = redis_lib.exceptions.ConnectionError("down")
    with mock.patch("apps.lounge.services.get_redis", return_value=broken):
        res = api_client.get(f"/api/v1/posts/{post.pk}")
    assert res.status_code == 200
    assert res.json()["data"]["view_count"] == 0


def test_deleted_post_not_counted(api_client: APIClient, make_user: Any) -> None:
    post = _make_post(make_user)
    Post.objects.filter(pk=post.pk).update(deleted_at=post.created_at)
    assert api_client.get(f"/api/v1/posts/{post.pk}").status_code == 404
    assert get_redis().get(rkey("views", "post", post.pk)) is None


def test_beat_schedule_registered() -> None:
    from django.conf import settings

    entry = settings.CELERY_BEAT_SCHEDULE["lounge-flush-view-counts"]
    assert entry["task"] == "lounge.flush_view_counts"
