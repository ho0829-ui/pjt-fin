"""Pydantic schemas for the `control_room` domain (docs/openapi/core.yaml `ControlRoom*`,
`CacheToggle*`)."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictInt

ServiceName = Literal["core", "ai", "realtime", "worker"]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ServiceInstances(_Strict):
    name: ServiceName
    instances: int | None
    up: bool | None


class Traffic(_Strict):
    rps: float | None
    p95_ms: float | None
    error_rate: float | None


class RealtimeStats(_Strict):
    campus_online: int
    golden_bell_online: int | None
    connections: int | None
    messages_per_sec: float | None


class CacheStats(_Strict):
    enabled: bool
    disabled_until: datetime | None
    hit_rate: float | None
    toggle_available: bool


class AiStats(_Strict):
    mode: Literal["mock", "live"]
    llm_up: bool | None
    tokens_today: int
    budget_tokens: int | None
    cache_hit_rate: float | None


class QueueStats(_Strict):
    stream: str
    pending: int
    dlq: int


class GoldenBellStats(_Strict):
    live_event_id: int | None
    answers_per_sec: float | None


class ControlRoomMetrics(_Strict):
    generated_at: datetime
    source: Literal["prometheus", "redis_only"]
    services: list[ServiceInstances]
    traffic: Traffic
    realtime: RealtimeStats
    cache: CacheStats
    ai: AiStats
    queues: list[QueueStats]
    golden_bell: GoldenBellStats


class ControlRoomMetricsResponse(_Strict):
    data: ControlRoomMetrics


class CacheToggleRequest(_Strict):
    cache_enabled: StrictBool
    duration_sec: StrictInt = Field(default=30, ge=10, le=120)


class CacheToggleState(_Strict):
    enabled: bool
    disabled_until: datetime | None
    changed_at: datetime


class CacheToggleResponse(_Strict):
    data: CacheToggleState
