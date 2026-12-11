from __future__ import annotations

from datetime import UTC, date, datetime

import pytest

from apps.common.time import kst_now, service_date


def test_service_date_kst_boundary() -> None:
    before_midnight_kst = datetime(2026, 12, 11, 14, 59, 59, tzinfo=UTC)
    midnight_kst = datetime(2026, 12, 11, 15, 0, 0, tzinfo=UTC)

    assert service_date(before_midnight_kst) == date(2026, 12, 11)
    assert service_date(midnight_kst) == date(2026, 12, 12)


def test_kst_now_converts_to_seoul_timezone() -> None:
    dt = kst_now(datetime(2026, 12, 11, 15, 0, 0, tzinfo=UTC))

    assert dt.year == 2026
    assert dt.month == 12
    assert dt.day == 12
    assert dt.hour == 0
    assert str(dt.tzinfo) == "Asia/Seoul"


def test_service_date_rejects_naive_datetime() -> None:
    with pytest.raises(ValueError, match="timezone-aware"):
        service_date(datetime(2026, 12, 11, 12, 0, 0))
