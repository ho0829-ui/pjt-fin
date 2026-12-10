"""Review intervals (``review_schedules``): SM-2, simplified (06-ai.md §2 "복습 관리").

One quiz attempt updates every concept of its question. ``at`` is the attempt's
``created_at``, so the result does not depend on when the Worker delivers the message.

- quality ``q``: correct with no hint 5, after hint 1 → 4, after hint 2·3 → 3
- correct: ``streak + 1``; interval 1 day (1st), 3 days (2nd), then
  ``round(interval × ease)`` (at least +1 day, at most 180);
  ``ease += 0.1 − (5 − q)(0.08 + (5 − q)·0.02)`` → +0.10 / ±0 / −0.14, kept in [1.3, 3.0]
- wrong: ``streak = 0``, interval 1 day, ``ease −= 0.2`` (min 1.3)
- ``next_review_at = at + interval days`` (exactly: "오늘의 복습" compares it with KST
  midnight, so the day granularity comes for free)

Idempotency without an extra column: the attempt that produced a row is at
``next_review_at − interval_days``. An attempt at or before that moment was already
applied (redelivery) or is older than the one applied (out of order) → skipped.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta

DEFAULT_EASE = 2.5
MIN_EASE = 1.3
MAX_EASE = 3.0
WRONG_EASE_PENALTY = 0.2
MAX_INTERVAL_DAYS = 180
FIRST_INTERVAL_DAYS = 1
SECOND_INTERVAL_DAYS = 3


@dataclass(frozen=True, slots=True)
class ReviewState:
    interval_days: int
    ease: float
    streak: int
    next_review_at: datetime


def quality(hint_level: int) -> int:
    """SM-2 quality of a correct answer: hints lower it (5, 4, 3)."""
    return 5 - min(max(hint_level, 0), 2)


def _clamp_ease(value: float) -> float:
    return round(min(MAX_EASE, max(MIN_EASE, value)), 2)


def next_state(
    prev: ReviewState | None, *, is_correct: bool, hint_level: int, at: datetime
) -> ReviewState:
    ease = prev.ease if prev is not None else DEFAULT_EASE
    streak = prev.streak if prev is not None else 0
    interval = prev.interval_days if prev is not None else FIRST_INTERVAL_DAYS
    if not is_correct:
        new_ease = _clamp_ease(ease - WRONG_EASE_PENALTY)
        new_streak = 0
        new_interval = FIRST_INTERVAL_DAYS
    else:
        q = quality(hint_level)
        new_ease = _clamp_ease(ease + 0.1 - (5 - q) * (0.08 + (5 - q) * 0.02))
        new_streak = streak + 1
        if new_streak == 1:
            new_interval = FIRST_INTERVAL_DAYS
        elif new_streak == 2:
            new_interval = SECOND_INTERVAL_DAYS
        else:
            new_interval = max(interval + 1, round(interval * new_ease))
        new_interval = min(new_interval, MAX_INTERVAL_DAYS)
    return ReviewState(
        interval_days=new_interval,
        ease=new_ease,
        streak=new_streak,
        next_review_at=at + timedelta(days=new_interval),
    )


def last_applied_at(state: ReviewState) -> datetime:
    """When the attempt that produced ``state`` was made (see module docstring)."""
    return state.next_review_at - timedelta(days=state.interval_days)


def should_apply(prev: ReviewState | None, at: datetime) -> bool:
    return prev is None or at > last_applied_at(prev)
