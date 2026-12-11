from __future__ import annotations

from datetime import UTC, date, datetime
from zoneinfo import ZoneInfo

from django.conf import settings


def service_timezone(tz_name: str | None = None) -> ZoneInfo:
    """Return the service timezone (default: Asia/Seoul)."""
    return ZoneInfo(tz_name or getattr(settings, "SERVICE_TZ", "Asia/Seoul"))


def utc_now() -> datetime:
    """Return current UTC datetime (timezone-aware)."""
    return datetime.now(UTC)


def kst_now(now: datetime | None = None, *, tz_name: str | None = None) -> datetime:
    """Return the current datetime converted to the service timezone (KST)."""
    current = utc_now() if now is None else now
    if current.tzinfo is None:
        raise ValueError("now must be timezone-aware")
    return current.astimezone(service_timezone(tz_name))


def service_date(now: datetime | None = None, *, tz_name: str | None = None) -> date:
    """Return the KST service date for daily boundaries (limits, today's review)."""
    return kst_now(now, tz_name=tz_name).date()
