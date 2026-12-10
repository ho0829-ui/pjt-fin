"""Pydantic schemas for the `golden_bell` domain (docs/openapi/core.yaml `Gb*`).

Field names and required-ness follow the contract (tests check responses against it).
Public schemas never carry the correct answer or the explanation; only the admin ones do.
"""

from datetime import datetime
from typing import Annotated, Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field

GbEventStatus = Literal["scheduled", "live", "ended"]
GbPhase = Literal["waiting", "question", "closed", "reveal", "ended"]
GbRole = Literal["player", "host"]
QuestionKind = Literal["predict", "choice", "ox"]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class PaginationMeta(_Strict):
    next_cursor: str | None


class GbEvent(_Strict):
    id: int
    title: str
    scheduled_at: datetime
    status: GbEventStatus
    question_count: int
    time_limit_sec: int
    participant_count: int
    join_url: str


class GbEventListData(_Strict):
    events: list[GbEvent]


class GbEventListResponse(_Strict):
    data: GbEventListData


class GbEventResponse(_Strict):
    data: GbEvent


class GbJoinRequest(_Strict):
    mode: GbRole = "player"


class GbParticipant(_Strict):
    id: int
    nickname: str
    alive: bool
    is_guest: bool


class GbJoinResult(_Strict):
    ticket: str
    expires_at: datetime
    ws_path: str
    role: GbRole
    participant: GbParticipant | None
    event: GbEvent


class GbJoinResponse(_Strict):
    data: GbJoinResult


class GbRankingItem(_Strict):
    rank: int
    participant_id: int
    nickname: str
    score: int
    total_latency_ms: int
    is_guest: bool


class GbMyResult(_Strict):
    participant_id: int
    rank: int
    score: int
    total_latency_ms: int
    eliminated_at_seq: int | None


class GbResults(_Strict):
    event_id: int
    question_count: int
    participant_count: int
    rankings: list[GbRankingItem]
    me: GbMyResult | None


class GbResultsResponse(_Strict):
    data: GbResults
    meta: PaginationMeta


class GbCreateEventRequest(_Strict):
    title: Annotated[str, Field(min_length=1, max_length=100)]
    scheduled_at: AwareDatetime
    time_limit_sec: Annotated[int, Field(ge=5, le=60)] = 15
    question_ids: Annotated[
        list[Annotated[int, Field(ge=1, le=2**63 - 1)]], Field(min_length=1, max_length=30)
    ]


class GbAdminQuestion(_Strict):
    seq: int
    question_id: int
    experiment_slug: str
    building_slug: str
    kind: QuestionKind
    body: str
    choices: list[str]
    answer: int
    explanation: str


class GbPoolQuestion(_Strict):
    question_id: int
    experiment_slug: str
    experiment_title: str
    building_slug: str
    kind: QuestionKind
    body: str
    choices: list[str]
    answer: int
    explanation: str


class GbLiveState(_Strict):
    event_id: int
    status: GbEventStatus
    phase: GbPhase | None
    seq: int
    question_count: int
    deadline_at: datetime | None
    answer_grace_ms: int
    alive: int
    participant_count: int


class GbLiveStateResponse(_Strict):
    data: GbLiveState


class GbAdminEvent(GbEvent):
    questions: list[GbAdminQuestion]
    live: GbLiveState


class GbAdminEventResponse(_Strict):
    data: GbAdminEvent


class GbAdminEventListData(_Strict):
    events: list[GbEvent]


class GbAdminEventListResponse(_Strict):
    data: GbAdminEventListData
    meta: PaginationMeta


class GbQuestionPoolData(_Strict):
    questions: list[GbPoolQuestion]


class GbQuestionPoolResponse(_Strict):
    data: GbQuestionPoolData
    meta: PaginationMeta
