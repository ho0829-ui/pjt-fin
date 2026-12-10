from datetime import UTC, date, datetime
from zoneinfo import ZoneInfo

from campus_common.config import get_settings


def service_timezone(tz_name: str | None = None) -> ZoneInfo:
    """Return the service timezone (default: Asia/Seoul from SERVICE_TZ)."""
    return ZoneInfo(tz_name or get_settings().service_tz)


def utc_now() -> datetime:
    """Return current UTC datetime (timezone-aware)."""
    return datetime.now(UTC)


def service_date(now: datetime | None = None, *, tz_name: str | None = None) -> date:
    """Return the current service date in KST (D34).

    All stored/API timestamps stay UTC, while day boundaries (daily limits,
    "today's review", etc.) use the service timezone (Asia/Seoul).
    """
    current = utc_now() if now is None else now
    if current.tzinfo is None:
        raise ValueError("now must be timezone-aware")
    return current.astimezone(service_timezone(tz_name)).date()
