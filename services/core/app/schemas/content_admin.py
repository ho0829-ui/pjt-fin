"""Pydantic schemas for the `content_admin` domain (docs/openapi/core.yaml `ContentSync*`)."""

from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, StrictBool, StringConstraints

# Same rule as the Worker's `only` check (building slug, at most 64 characters).
BuildingSlug = Annotated[
    str, StringConstraints(pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$", max_length=64)
]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ContentSyncRequest(_Strict):
    only: BuildingSlug | None = None
    force: StrictBool = False


class ContentSyncAccepted(_Strict):
    message_id: str
    requested_at: datetime
    only: str | None
    force: bool


class ContentSyncAcceptedResponse(_Strict):
    data: ContentSyncAccepted


class ContentSyncLastResult(_Strict):
    message_id: str
    status: Literal["ok", "invalid", "conflict"]
    finished_at: datetime
    only: str | None
    force: bool
    requested_by: str | None
    total_changes: int
    warnings: int
    errors: int


class ContentSyncFailure(_Strict):
    message_id: str
    reason: str
    failed_at: datetime
    only: str | None
    requested_by: str | None


class ContentSyncStatus(_Strict):
    pending: int
    last_result: ContentSyncLastResult | None
    recent_failures: list[ContentSyncFailure]


class ContentSyncStatusResponse(_Strict):
    data: ContentSyncStatus
