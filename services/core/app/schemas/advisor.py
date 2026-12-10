"""Pydantic schemas for the `advisor` domain (core.yaml `/advisor/*`, field names 1:1).

`simulator_config` keeps the per-type shape the AI validated before saving; `type_key` tells
which (`AdvisorAssignmentDetail` oneOf, the same rule as `ExperimentDetail.config`).
"""

from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict

from app.schemas.experiments import ExperimentTypeKey, QuestionItem

AssignmentKind = Literal["misconception_lab", "review"]
AssignmentStatus = Literal["assigned", "done", "expired"]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class AdvisorAssignmentItem(_Strict):
    id: int
    experiment_id: int
    experiment_slug: str
    experiment_title: str
    building_slug: str
    type_key: ExperimentTypeKey
    kind: AssignmentKind
    misconception: str | None
    reason: str
    status: AssignmentStatus
    due_at: datetime | None
    created_at: datetime
    updated_at: datetime


class AdvisorAssignmentDetail(_Strict):
    id: int
    experiment_id: int
    experiment_slug: str
    experiment_title: str
    building_slug: str
    type_key: ExperimentTypeKey
    kind: AssignmentKind
    misconception_id: str | None
    misconception: str | None
    reason: str
    status: AssignmentStatus
    due_at: datetime | None
    created_at: datetime
    updated_at: datetime
    simulator_config: dict[str, Any]
    questions: list[QuestionItem]


class PaginationMeta(_Strict):
    next_cursor: str | None


class AdvisorAssignmentList(_Strict):
    assignments: list[AdvisorAssignmentItem]


class AdvisorAssignmentListResponse(_Strict):
    data: AdvisorAssignmentList
    meta: PaginationMeta


class AdvisorAssignmentResponse(_Strict):
    data: AdvisorAssignmentItem


class AdvisorAssignmentDetailResponse(_Strict):
    data: AdvisorAssignmentDetail


class ReviewExperimentRef(_Strict):
    slug: str
    title: str
    type_key: ExperimentTypeKey


class ReviewItem(_Strict):
    concept_id: int
    concept_slug: str
    concept_name: str
    building_slug: str
    next_review_at: datetime
    interval_days: int
    streak: int
    overdue: bool
    experiments: list[ReviewExperimentRef]
    questions: list[QuestionItem]


class TodayReviews(_Strict):
    service_date: date
    total: int
    reviews: list[ReviewItem]


class TodayReviewsResponse(_Strict):
    data: TodayReviews
