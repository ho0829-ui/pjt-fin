"""Request/response of ``POST /internal/advisor/run`` (ai.yaml ``AdvisorRunRequest``/``Result``)."""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StrictInt

INT64_MAX = (1 << 63) - 1

Trigger = Literal["attempt", "golden_bell", "schedule"]
RunStatus = Literal["completed", "skipped", "failed"]
SkipReason = Literal["not_verified", "daily_limit", "budget_exceeded", "duplicate", "nothing_to_do"]

Id64 = Annotated[StrictInt, Field(ge=1, le=INT64_MAX)]


class AdvisorRunRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    user_id: Id64
    trigger: Trigger
    attempt_id: Id64 | None = None
    event_id: Id64 | None = None


class AdvisorRunResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    agent_run_id: int | None
    status: RunStatus
    reason: SkipReason | None
    assignment_ids: list[int]
    reviews_updated: int
    tokens: int


class AdvisorRunResponse(BaseModel):
    data: AdvisorRunResult
