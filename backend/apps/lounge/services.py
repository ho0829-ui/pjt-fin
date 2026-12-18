"""Lounge domain services (F-LOUNGE, F1303 · D54 · D63).

Views stay thin: validation of request shapes happens in serializers, state rules and
permissions live here so F-CONF (``create_discussion_post``) and Celery reuse them.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any

import redis
from django.conf import settings
from django.db import IntegrityError, transaction
from django.db.models import Exists, F, OuterRef, Q, QuerySet
from django.db.models.functions import Greatest, Lower

from apps.accounts.models import User
from apps.common.exceptions import (
    AuthRequired,
    Conflict,
    ErrorCode,
    Forbidden,
    NotFound,
    ValidationFailed,
)
from apps.common.ratelimit import RateLimitResult, enforce_rate_limit
from apps.common.redis import get_redis, rkey
from apps.common.time import utc_now
from apps.lounge.models import Comment, Post, PostCategory, PostLike

logger = logging.getLogger(__name__)

COMMUNITY_WRITE_SCOPE = "community_write"
SEARCH_QUERY_MAX_LENGTH = 100
# Categories a user may pick directly. ``conference`` posts are created only by
# ``create_discussion_post`` when a conference submission is accepted (D63).
USER_CATEGORIES = (PostCategory.QUESTION, PostCategory.FREE)


# --- helpers -------------------------------------------------------------------------------


def _views_key(post_id: int) -> str:
    return rkey("views", "post", post_id)


def _views_dirty_key() -> str:
    return rkey("views", "dirty")


def enforce_community_write_limit(user: User) -> RateLimitResult | None:
    """Per-user 1-minute limit shared by post and comment creation (``rl:community_write``)."""
    limit = int(getattr(settings, "COMMUNITY_WRITE_RATE_LIMIT_PER_MIN", 10))
    return enforce_rate_limit(COMMUNITY_WRITE_SCOPE, user.pk, limit)


def _ensure_author(owner_id: int, user: User) -> None:
    if owner_id != user.pk:
        raise Forbidden(code=ErrorCode.FORBIDDEN, message="작성자만 할 수 있어요.")


def live_posts() -> QuerySet[Post]:
    return Post.objects.filter(deleted_at__isnull=True).select_related("user")


def get_live_post(post_id: int, *, for_update: bool = False) -> Post:
    qs = Post.objects.filter(pk=post_id, deleted_at__isnull=True)
    if for_update:
        qs = qs.select_for_update()
    post = qs.select_related("user").first() if not for_update else qs.first()
    if post is None:
        raise NotFound(message="게시글을 찾을 수 없어요.")
    return post


def _get_live_comment(comment_id: int, *, for_update: bool = False) -> Comment:
    qs = Comment.objects.filter(
        pk=comment_id, deleted_at__isnull=True, post__deleted_at__isnull=True
    )
    if for_update:
        qs = qs.select_for_update(of=("self",))
    comment = qs.first()
    if comment is None:
        raise NotFound(message="댓글을 찾을 수 없어요.")
    return comment


# --- posts ---------------------------------------------------------------------------------


@dataclass(frozen=True)
class PostFilters:
    category: str | None = None
    q: str | None = None
    author: str | None = None


def list_posts(filters: PostFilters, *, user: Any) -> QuerySet[Post]:
    qs = live_posts()
    if filters.category:
        qs = qs.filter(category=filters.category)
    if filters.q:
        qs = qs.filter(Q(title__icontains=filters.q) | Q(body__icontains=filters.q))
    if filters.author:
        if filters.author == "me":
            if not isinstance(user, User):
                raise AuthRequired()
            qs = qs.filter(user_id=user.pk)
        else:
            qs = qs.alias(_author_nick=Lower("user__nickname")).filter(
                _author_nick=filters.author.lower(),
                user__deleted_at__isnull=True,
                user__is_active=True,
            )
    return qs


def create_post(
    *,
    user: User,
    category: str,
    title: str,
    body: str,
    simulator_state: dict[str, Any] | None = None,
) -> tuple[Post, RateLimitResult | None]:
    if category not in USER_CATEGORIES:
        raise ValidationFailed(details={"category": ["질문 또는 자유 글만 쓸 수 있어요."]})
    rl = enforce_community_write_limit(user)
    post = Post.objects.create(
        user=user,
        category=category,
        title=title,
        body=body,
        simulator_state=simulator_state,
    )
    return post, rl


def update_post(*, user: User, post_id: int, changes: dict[str, Any]) -> Post:
    with transaction.atomic():
        post = get_live_post(post_id, for_update=True)
        _ensure_author(post.user_id, user)
        if "category" in changes and changes["category"] != post.category:
            new_category = changes["category"]
            if post.category == PostCategory.CONFERENCE:
                raise ValidationFailed(
                    details={"category": ["학회 토론 글의 카테고리는 바꿀 수 없어요."]}
                )
            if new_category not in USER_CATEGORIES:
                raise ValidationFailed(details={"category": ["학회 토론 글로는 바꿀 수 없어요."]})
            if post.accepted_comment_id is not None:
                raise Conflict(message="채택된 답변이 있는 질문은 카테고리를 바꿀 수 없어요.")
        fields = []
        for name in ("category", "title", "body", "simulator_state"):
            if name in changes:
                setattr(post, name, changes[name])
                fields.append(name)
        if fields:
            post.save(update_fields=[*fields, "updated_at"])
    return get_live_post(post_id)


def delete_post(*, user: User, post_id: int) -> None:
    with transaction.atomic():
        post = get_live_post(post_id, for_update=True)
        _ensure_author(post.user_id, user)
        if post.category == PostCategory.CONFERENCE:
            raise Forbidden(code=ErrorCode.FORBIDDEN, message="학회 토론 글은 삭제할 수 없어요.")
        post.deleted_at = utc_now()
        post.save(update_fields=["deleted_at", "updated_at"])


def create_discussion_post(*, user: User, title: str, body: str) -> Post:
    """Create the 1:1 lounge discussion post for an accepted conference submission (F-CONF).

    Call it inside the caller's transaction (the acceptance and the post commit together).
    No rate limit: it is a server-side side effect of an admin decision.
    """
    return Post.objects.create(
        user=user,
        category=PostCategory.CONFERENCE,
        title=title[: Post._meta.get_field("title").max_length],
        body=body,
    )


# --- views (Redis counter + Celery flush) --------------------------------------------------


def record_view(post_id: int) -> int:
    """INCR ``views:post:{id}`` + SADD ``views:dirty``; returns the pending (unflushed) count.

    View counting must never break reading a post: Redis errors are logged and ignored.
    """
    try:
        pipe = get_redis().pipeline(transaction=True)
        pipe.incr(_views_key(post_id))
        pipe.sadd(_views_dirty_key(), post_id)
        pending, _ = pipe.execute()
        return int(pending)
    except redis.exceptions.RedisError as exc:
        logger.warning("lounge view count skipped (%s)", type(exc).__name__)
        return 0


# Atomically take one batch: SPOP n ids, then GETDEL each counter (KEYS/SCAN never used).
_TAKE_BATCH_LUA = """
local ids = redis.call('SPOP', KEYS[1], tonumber(ARGV[1]))
local out = {}
for _, id in ipairs(ids) do
  local key = ARGV[2] .. id
  local n = redis.call('GET', key)
  redis.call('DEL', key)
  table.insert(out, id)
  table.insert(out, n or '0')
end
return out
"""


def flush_view_counts(*, batch_size: int = 500, max_batches: int = 20) -> int:
    """Move pending Redis view counts into ``posts.view_count``. Returns views applied."""
    client = get_redis()
    dirty_key = _views_dirty_key()
    # rkey() drops empty segments, so add the separator for "<prefix>views:post:" + id.
    counter_prefix = rkey("views", "post") + ":"
    applied = 0
    for _ in range(max_batches):
        raw = client.eval(_TAKE_BATCH_LUA, 1, dirty_key, str(batch_size), counter_prefix)
        if not raw:
            break
        pairs: dict[int, int] = {}
        for i in range(0, len(raw), 2):
            post_id = int(raw[i])
            count = int(raw[i + 1])
            if count > 0:
                pairs[post_id] = pairs.get(post_id, 0) + count
        try:
            with transaction.atomic():
                for post_id, count in pairs.items():
                    Post.objects.filter(pk=post_id).update(view_count=F("view_count") + count)
        except Exception:
            _restore_batch(client, pairs)
            raise
        applied += sum(pairs.values())
    return applied


def _restore_batch(client: Any, pairs: dict[int, int]) -> None:
    if not pairs:
        return
    pipe = client.pipeline(transaction=True)
    for post_id, count in pairs.items():
        pipe.incrby(_views_key(post_id), count)
        pipe.sadd(_views_dirty_key(), post_id)
    pipe.execute()


def pending_views(post_id: int) -> int:
    try:
        raw = get_redis().get(_views_key(post_id))
    except redis.exceptions.RedisError:
        return 0
    return int(raw or 0)


# --- comments ------------------------------------------------------------------------------


def list_comments(post_id: int) -> QuerySet[Comment]:
    """Live comments plus deleted ones that still have live replies (shown as placeholders)."""
    get_live_post(post_id)
    live_reply = Comment.objects.filter(parent_id=OuterRef("pk"), deleted_at__isnull=True)
    return (
        Comment.objects.filter(post_id=post_id)
        .filter(Q(deleted_at__isnull=True) | Q(Exists(live_reply)))
        .select_related("user")
    )


def create_comment(
    *, user: User, post_id: int, body: str, parent_id: int | None
) -> tuple[Comment, RateLimitResult | None]:
    with transaction.atomic():
        post = get_live_post(post_id, for_update=True)
        parent: Comment | None = None
        if parent_id is not None:
            parent = Comment.objects.filter(
                pk=parent_id, post_id=post.pk, deleted_at__isnull=True
            ).first()
            if parent is None:
                raise ValidationFailed(
                    details={"parent_id": ["이 글의 댓글에만 답글을 달 수 있어요."]}
                )
            if parent.parent_id is not None:
                raise ValidationFailed(
                    details={"parent_id": ["답글에는 다시 답글을 달 수 없어요."]}
                )
        rl = enforce_community_write_limit(user)
        comment = Comment.objects.create(post=post, user=user, parent=parent, body=body)
        Post.objects.filter(pk=post.pk).update(comment_count=F("comment_count") + 1)
    return comment, rl


def update_comment(*, user: User, comment_id: int, body: str) -> Comment:
    with transaction.atomic():
        comment = _get_live_comment(comment_id, for_update=True)
        _ensure_author(comment.user_id, user)
        comment.body = body
        comment.save(update_fields=["body", "updated_at"])
    return Comment.objects.select_related("user").get(pk=comment_id)


def delete_comment(*, user: User, comment_id: int) -> None:
    with transaction.atomic():
        post_id = (
            Comment.objects.filter(
                pk=comment_id, deleted_at__isnull=True, post__deleted_at__isnull=True
            )
            .values_list("post_id", flat=True)
            .first()
        )
        if post_id is None:
            raise NotFound(message="댓글을 찾을 수 없어요.")
        get_live_post(post_id, for_update=True)
        comment = _get_live_comment(comment_id, for_update=True)
        _ensure_author(comment.user_id, user)
        comment.deleted_at = utc_now()
        comment.save(update_fields=["deleted_at", "updated_at"])
        Post.objects.filter(pk=post_id).update(comment_count=Greatest(F("comment_count") - 1, 0))
        Post.objects.filter(pk=post_id, accepted_comment_id=comment.pk).update(
            accepted_comment=None
        )


# --- likes ---------------------------------------------------------------------------------


def like_post(*, user: User, post_id: int) -> tuple[bool, int]:
    """Returns (created, like_count). Idempotent: a repeat like is a no-op."""
    get_live_post(post_id)
    try:
        with transaction.atomic():
            PostLike.objects.create(post_id=post_id, user=user)
            Post.objects.filter(pk=post_id).update(like_count=F("like_count") + 1)
            created = True
    except IntegrityError:
        created = False
    return created, Post.objects.values_list("like_count", flat=True).get(pk=post_id)


def unlike_post(*, user: User, post_id: int) -> None:
    get_live_post(post_id)
    with transaction.atomic():
        deleted, _ = PostLike.objects.filter(post_id=post_id, user=user).delete()
        if deleted:
            Post.objects.filter(pk=post_id).update(like_count=Greatest(F("like_count") - 1, 0))


# --- accepted answer -----------------------------------------------------------------------


def set_accepted_comment(*, user: User, post_id: int, comment_id: int) -> Post:
    with transaction.atomic():
        post = get_live_post(post_id, for_update=True)
        _ensure_author(post.user_id, user)
        if post.category != PostCategory.QUESTION:
            raise Conflict(message="질문 글에서만 답변을 채택할 수 있어요.")
        comment = Comment.objects.filter(
            pk=comment_id, post_id=post.pk, deleted_at__isnull=True
        ).first()
        if comment is None:
            raise ValidationFailed(details={"comment_id": ["이 글의 댓글만 채택할 수 있어요."]})
        if comment.user_id == user.pk:
            raise ValidationFailed(details={"comment_id": ["내 댓글은 채택할 수 없어요."]})
        post.accepted_comment = comment
        post.save(update_fields=["accepted_comment", "updated_at"])
    return get_live_post(post_id)


def clear_accepted_comment(*, user: User, post_id: int) -> None:
    with transaction.atomic():
        post = get_live_post(post_id, for_update=True)
        _ensure_author(post.user_id, user)
        if post.category != PostCategory.QUESTION:
            raise Conflict(message="질문 글에서만 답변을 채택할 수 있어요.")
        if post.accepted_comment_id is not None:
            post.accepted_comment = None
            post.save(update_fields=["accepted_comment", "updated_at"])
