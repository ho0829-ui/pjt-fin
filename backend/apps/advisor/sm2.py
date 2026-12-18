"""Simplified SM-2 spaced repetition scheduler (03-database.md §8, 06-ai.md §2).

Quality score ``q`` for a correct answer is derived from ``hint_level``:
  - hint 0 -> q = 5 (ease +0.10)
  - hint 1 -> q = 4 (ease +0.00)
  - hint 2 or 3 -> q = 3 (ease -0.14)

Correct answers increment ``streak`` and schedule intervals of 1 day, 3 days,
then ``round(interval * ease)`` (at least ``interval + 1``, capped at 180 days).
Wrong answers reset ``streak`` to 0, shorten interval to 1 day, and reduce
``ease`` by 0.2 (floored at 1.3).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta

DEFAULT_EASE = 2.5
MIN_EASE = 1.3
MAX_EASE = 3.0
WRONG_EASE_PENALTY = 0.2
FIRST_INTERVAL_DAYS = 1
SECOND_INTERVAL_DAYS = 3
MAX_INTERVAL_DAYS = 180


@dataclass(frozen=True, slots=True)
class ReviewState:
    interval_days: int
    ease: float
    streak: int
    next_review_at: datetime


def quality(hint_level: int) -> int:
    """Map hint level (0..3) to SM-2 quality (5, 4, 3)."""
    return 5 - min(max(int(hint_level), 0), 2)


def _clamp_ease(value: float) -> float:
    return round(min(MAX_EASE, max(MIN_EASE, value)), 2)


def next_state(
    prev: ReviewState | None,
    *,
    is_correct: bool,
    hint_level: int,
    at: datetime,
) -> ReviewState:
    """Compute the next SM-2 review state from an attempt at ``at`` (UTC)."""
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


def should_apply(prev: ReviewState | None, at: datetime) -> bool:
    """Return False when an older out-of-order attempt arrives after a newer one."""
    if prev is None:
        return True
    last_applied_at = prev.next_review_at - timedelta(days=prev.interval_days)
    return at >= last_applied_at
