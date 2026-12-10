"""Business logic for the `advisor` domain (core.yaml `/advisor/*`, 04-api.md §1 지도교수).

- Reads only, except `complete` (`assigned`·`expired` → `done`, idempotent). Unverified
  accounts get 200 like everyone else (they just have nothing, D32).
- Someone else's task and an unknown id are the same 404.
- Cursor: base64url JSON `{"created_at": ISO-8601, "id": n}` of the last row (newest first).
- "Today" is the KST service date: due = `next_review_at < tomorrow 0:00 KST`, overdue =
  `next_review_at < today 0:00 KST` (D36, the same rule as `/me/lab` `due_reviews_count`).
"""

import base64
import binascii
import json
from datetime import date, datetime, time, timedelta

from sqlalchemy.ext.asyncio import AsyncSession

from app.repositories import advisor as repo
from app.schemas.advisor import (
    AdvisorAssignmentDetail,
    AdvisorAssignmentItem,
    AdvisorAssignmentList,
    AdvisorAssignmentListResponse,
    PaginationMeta,
    ReviewExperimentRef,
    ReviewItem,
    TodayReviews,
)
from app.schemas.experiments import QuestionItem
from campus_common import AppError, ErrorCode, service_date, service_timezone, utc_now
from campus_common.models import Question

TODAY_REVIEWS_LIMIT = 100
DONE = "done"


def _not_found() -> AppError:
    return AppError(ErrorCode.NOT_FOUND, 404, "과제를 찾을 수 없어요.")


def _bad_cursor() -> AppError:
    return AppError(
        ErrorCode.VALIDATION_FAILED,
        400,
        "입력값을 확인해 주세요.",
        details={
            "errors": [{"loc": ["query", "cursor"], "msg": "잘못된 커서입니다", "type": "cursor"}]
        },
    )


def encode_cursor(created_at: datetime, assignment_id: int) -> str:
    raw = json.dumps({"created_at": created_at.isoformat(), "id": assignment_id})
    return base64.urlsafe_b64encode(raw.encode()).decode().rstrip("=")


def decode_cursor(value: str) -> repo.Cursor:
    try:
        padded = value + "=" * (-len(value) % 4)
        data = json.loads(base64.urlsafe_b64decode(padded.encode("ascii")))
        created_at = datetime.fromisoformat(data["created_at"])
        assignment_id = data["id"]
    except (ValueError, TypeError, KeyError, binascii.Error, UnicodeError):
        raise _bad_cursor() from None
    if (
        created_at.tzinfo is None
        or not isinstance(assignment_id, int)
        or isinstance(assignment_id, bool)
        or not 1 <= assignment_id < 1 << 63
    ):
        raise _bad_cursor()
    return repo.Cursor(created_at=created_at, id=assignment_id)


def _item(row: repo.AssignmentRow) -> AdvisorAssignmentItem:
    a = row.assignment
    return AdvisorAssignmentItem(
        id=a.id,
        experiment_id=a.experiment_id,
        experiment_slug=row.experiment_slug,
        experiment_title=row.experiment_title,
        building_slug=row.building_slug,
        type_key=row.type_key,  # type: ignore[arg-type]  # FK → experiment_types.key
        kind=a.kind,  # type: ignore[arg-type]
        misconception=a.misconception,
        reason=a.reason,
        status=a.status,  # type: ignore[arg-type]
        due_at=a.due_at,
        created_at=a.created_at,
        updated_at=a.updated_at,
    )


def _question(q: Question) -> QuestionItem:
    return QuestionItem(id=q.id, key=q.key, kind=q.kind, body=q.body, choices=q.choices)  # type: ignore[arg-type]


async def list_assignments(
    session: AsyncSession, user_id: int, *, status: str | None, cursor: str | None, limit: int
) -> AdvisorAssignmentListResponse:
    after = decode_cursor(cursor) if cursor is not None else None
    rows = await repo.list_assignments(
        session, user_id, status=status, after=after, limit=limit + 1
    )
    page = rows[:limit]
    next_cursor = None
    if len(rows) > limit:
        last = page[-1].assignment
        next_cursor = encode_cursor(last.created_at, last.id)
    return AdvisorAssignmentListResponse(
        data=AdvisorAssignmentList(assignments=[_item(r) for r in page]),
        meta=PaginationMeta(next_cursor=next_cursor),
    )


async def get_assignment(
    session: AsyncSession, user_id: int, assignment_id: int
) -> AdvisorAssignmentDetail:
    row = await repo.get_assignment(session, user_id, assignment_id)
    if row is None:
        raise _not_found()
    a = row.assignment
    questions = (
        await repo.assignment_questions(session, a.experiment_id, a.misconception_id)
        if row.experiment_status == repo.PUBLISHED
        else []  # the experiment went back to draft: no questions (D45 L6)
    )
    return AdvisorAssignmentDetail(
        **_item(row).model_dump(),
        misconception_id=a.misconception_id,
        simulator_config=a.simulator_config,
        questions=[_question(q) for q in questions],
    )


async def complete_assignment(
    session: AsyncSession, user_id: int, assignment_id: int
) -> AdvisorAssignmentItem:
    row = await repo.get_assignment(session, user_id, assignment_id, for_update=True)
    if row is None:
        raise _not_found()
    if row.assignment.status == DONE:  # idempotent: nothing changes
        item = _item(row)
        await session.rollback()  # release the row lock (rollback expires loaded rows)
        return item
    await repo.mark_done(session, assignment_id)  # assigned / expired → done (late counts)
    await session.commit()
    row = await repo.get_assignment(session, user_id, assignment_id)
    assert row is not None
    return _item(row)


def _kst_midnight(day: date) -> datetime:
    return datetime.combine(day, time.min, tzinfo=service_timezone())


async def today_reviews(session: AsyncSession, user_id: int) -> TodayReviews:
    today = service_date(utc_now())
    start = _kst_midnight(today)
    before = _kst_midnight(today + timedelta(days=1))
    total = await repo.count_due_reviews(session, user_id, before)
    due = await repo.due_reviews(session, user_id, before, TODAY_REVIEWS_LIMIT) if total else []
    concept_ids = [concept.id for _, concept, _ in due]
    experiments = await repo.review_experiments(session, concept_ids)
    questions = await repo.review_questions(session, concept_ids)
    return TodayReviews(
        service_date=today,
        total=total,
        reviews=[
            ReviewItem(
                concept_id=concept.id,
                concept_slug=concept.slug,
                concept_name=concept.name,
                building_slug=building_slug,
                next_review_at=schedule.next_review_at,
                interval_days=schedule.interval_days,
                streak=schedule.streak,
                overdue=schedule.next_review_at < start,
                experiments=[
                    ReviewExperimentRef(slug=s, title=t, type_key=k)  # type: ignore[arg-type]
                    for s, t, k in experiments.get(concept.id, [])
                ],
                questions=[_question(q) for q in questions.get(concept.id, [])],
            )
            for schedule, concept, building_slug in due
        ],
    )
