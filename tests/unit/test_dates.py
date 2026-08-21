from datetime import UTC, date, datetime

from receptionist.domain.dates import ist_today, resolve_relative


def test_resolve_relative():
    # 2026-08-19 23:30 UTC is 2026-08-20 05:00 IST
    now = datetime(2026, 8, 19, 23, 30, tzinfo=UTC)
    assert ist_today(now) == date(2026, 8, 20)
    
    assert resolve_relative("tomorrow", now) == date(2026, 8, 21)
    
    # 2026-08-20 is a Thursday. Next Monday should be 2026-08-24.
    assert resolve_relative("monday", now) == date(2026, 8, 24)
