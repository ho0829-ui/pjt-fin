from __future__ import annotations

import base64
import binascii
import json
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, Protocol

from django.apps import apps as django_apps
from django.conf import settings
from django.utils.module_loading import import_string

from apps.common.exceptions import ErrorCode, ServiceUnavailable, ValidationFailed
from apps.goldenbell.redis_lua import QUESTION_KINDS, answer_index, question_choices


@dataclass(frozen=True)
class QuestionSnapshot:
    """Normalized question data copied into GbQuestion at event creation time (D59)."""

    question_id: int | None
    experiment_slug: str
    experiment_title: str
    building_slug: str
    kind: str
    body: str
    choices: list[str]
    answer: int
    explanation: str


class QuestionSource(Protocol):
    """Adapter boundary between goldenbell (A) and quizzes.Question (B) (D59)."""

    def get_many(self, ids: Sequence[int]) -> list[QuestionSnapshot]:
        """Return verified & golden_bell_ok snapshots in requested id order, or raise 400."""
        ...

    def pool(
        self,
        *,
        building_slug: str | None = None,
        cursor: str | None = None,
        limit: int = 20,
    ) -> tuple[list[QuestionSnapshot], str | None]:
        """Return a cursor-paginated pool of eligible questions and next_cursor."""
        ...


def _encode_id_cursor(last_id: int) -> str:
    raw = json.dumps({"id": last_id}, separators=(",", ":")).encode("ascii")
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _decode_id_cursor(cursor: str | None) -> int | None:
    if cursor is None:
        return None
    if not cursor or not all(c.isalnum() or c in "-_" for c in cursor):
        raise ValidationFailed(details={"cursor": ["유효하지 않은 커서예요."]})
    try:
        padded = cursor + "=" * (-len(cursor) % 4)
        payload = json.loads(base64.urlsafe_b64decode(padded.encode("ascii")).decode("ascii"))
    except (ValueError, UnicodeDecodeError, binascii.Error) as exc:
        raise ValidationFailed(details={"cursor": ["유효하지 않은 커서예요."]}) from exc
    if (
        not isinstance(payload, dict)
        or set(payload.keys()) != {"id"}
        or not isinstance(payload["id"], int)
        or isinstance(payload["id"], bool)
        or payload["id"] < 1
    ):
        raise ValidationFailed(details={"cursor": ["유효하지 않은 커서예요."]})
    return int(payload["id"])


class DjangoQuizzesQuestionSource:
    """Default QuestionSource reading B's quizzes.Question model lazily via apps.get_model."""

    def _get_question_model(self) -> Any:
        try:
            return django_apps.get_model("quizzes", "Question")
        except LookupError as exc:
            raise ServiceUnavailable(
                code=ErrorCode.SERVICE_UNAVAILABLE,
                message="문제 은행 준비 전이에요.",
            ) from exc

    def _to_snapshot(self, q: Any) -> QuestionSnapshot:
        experiment = getattr(q, "experiment", None)
        building = getattr(experiment, "building", None) if experiment is not None else None
        kind = str(getattr(q, "kind", ""))
        raw_choices = getattr(q, "choices", None)
        choices = question_choices(kind, raw_choices)
        idx = answer_index(kind, choices, getattr(q, "answer", None))
        return QuestionSnapshot(
            question_id=int(q.pk),
            experiment_slug=str(getattr(experiment, "slug", "") or ""),
            experiment_title=str(getattr(experiment, "title", "") or ""),
            building_slug=str(getattr(building, "slug", "") or ""),
            kind=kind,
            body=str(getattr(q, "body", "")),
            choices=choices,
            answer=idx,
            explanation=str(getattr(q, "explanation", "") or ""),
        )

    def get_many(self, ids: Sequence[int]) -> list[QuestionSnapshot]:
        question_model = self._get_question_model()
        unique_ids = list(dict.fromkeys(int(i) for i in ids))
        if len(unique_ids) != len(ids):
            raise ValidationFailed(
                details={"question_ids": ["같은 문제를 중복해서 넣을 수 없어요."]}
            )
        rows = (
            question_model.objects.select_related("experiment__building")
            .filter(
                pk__in=unique_ids,
                verified=True,
                golden_bell_ok=True,
                kind__in=QUESTION_KINDS,
            )
            .all()
        )
        by_id: dict[int, QuestionSnapshot] = {}
        for row in rows:
            try:
                by_id[int(row.pk)] = self._to_snapshot(row)
            except ValueError:
                continue

        missing = [qid for qid in ids if int(qid) not in by_id]
        if missing:
            raise ValidationFailed(
                details={
                    "question_ids": [f"골든벨에 출제할 수 없는 문제가 포함되어 있어요: {missing}"]
                }
            )
        return [by_id[int(qid)] for qid in ids]

    def pool(
        self,
        *,
        building_slug: str | None = None,
        cursor: str | None = None,
        limit: int = 20,
    ) -> tuple[list[QuestionSnapshot], str | None]:
        question_model = self._get_question_model()
        after_id = _decode_id_cursor(cursor)
        qs = (
            question_model.objects.select_related("experiment__building")
            .filter(
                verified=True,
                golden_bell_ok=True,
                kind__in=QUESTION_KINDS,
            )
            .order_by("id")
        )
        if building_slug:
            qs = qs.filter(experiment__building__slug=building_slug)
        if after_id is not None:
            qs = qs.filter(pk__gt=after_id)

        rows = list(qs[: limit + 1])
        has_more = len(rows) > limit
        page = rows[:limit]
        snapshots = [self._to_snapshot(row) for row in page]
        next_cursor = _encode_id_cursor(int(page[-1].pk)) if has_more and page else None
        return snapshots, next_cursor


class InMemoryQuestionSource:
    """In-memory QuestionSource for unit tests and deterministic seeding (D59)."""

    _items: dict[int, tuple[QuestionSnapshot, bool, bool]] = {}

    @classmethod
    def configure(cls, items: Sequence[tuple[QuestionSnapshot, bool, bool]]) -> None:
        """Register (snapshot, verified, golden_bell_ok) tuples for tests."""
        cls._items = {
            int(snap.question_id): (snap, verified, gb_ok)
            for snap, verified, gb_ok in items
            if snap.question_id is not None
        }

    @classmethod
    def clear(cls) -> None:
        cls._items = {}

    def get_many(self, ids: Sequence[int]) -> list[QuestionSnapshot]:
        unique_ids = list(dict.fromkeys(int(i) for i in ids))
        if len(unique_ids) != len(ids):
            raise ValidationFailed(
                details={"question_ids": ["같은 문제를 중복해서 넣을 수 없어요."]}
            )
        out: list[QuestionSnapshot] = []
        invalid: list[int] = []
        for qid in ids:
            entry = self._items.get(int(qid))
            if entry is None:
                invalid.append(int(qid))
                continue
            snap, verified, gb_ok = entry
            if not verified or not gb_ok or snap.kind not in QUESTION_KINDS:
                invalid.append(int(qid))
                continue
            out.append(snap)
        if invalid:
            raise ValidationFailed(
                details={
                    "question_ids": [f"골든벨에 출제할 수 없는 문제가 포함되어 있어요: {invalid}"]
                }
            )
        return out

    def pool(
        self,
        *,
        building_slug: str | None = None,
        cursor: str | None = None,
        limit: int = 20,
    ) -> tuple[list[QuestionSnapshot], str | None]:
        after_id = _decode_id_cursor(cursor)
        eligible = [
            snap
            for qid, (snap, verified, gb_ok) in sorted(self._items.items())
            if verified
            and gb_ok
            and snap.kind in QUESTION_KINDS
            and (building_slug is None or snap.building_slug == building_slug)
            and (after_id is None or qid > after_id)
        ]
        has_more = len(eligible) > limit
        page = eligible[:limit]
        next_cursor = (
            _encode_id_cursor(int(page[-1].question_id))
            if has_more and page and page[-1].question_id is not None
            else None
        )
        return page, next_cursor


def get_question_source() -> QuestionSource:
    dotted_path = getattr(
        settings,
        "GOLDEN_BELL_QUESTION_SOURCE",
        "apps.goldenbell.question_source.DjangoQuizzesQuestionSource",
    )
    source_cls = import_string(dotted_path)
    return source_cls()
