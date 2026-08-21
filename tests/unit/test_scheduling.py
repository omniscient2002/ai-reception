from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from receptionist.domain.intervals import Interval
from receptionist.domain.scheduling import BookingPolicy, compute_slots

IST = ZoneInfo("Asia/Kolkata")

@pytest.fixture
def policy():
    return BookingPolicy(
        min_notice=timedelta(hours=2),
        max_advance=timedelta(days=30),
        granularity=timedelta(minutes=15)
    )

def test_compute_slots_basic(policy):
    now_ist = datetime(2026, 8, 19, 9, 0, tzinfo=IST)
    now_utc = now_ist.astimezone(UTC)
    
    work_start = datetime(2026, 8, 19, 10, 0, tzinfo=IST).astimezone(UTC)
    work_end = datetime(2026, 8, 19, 13, 30, tzinfo=IST).astimezone(UTC)
    
    windows = [Interval(work_start, work_end)]
    
    slots = compute_slots(
        work_windows=windows,
        blocks=[],
        existing=[],
        duration=timedelta(minutes=30),
        buffer_after=timedelta(minutes=10),
        buffer_before=timedelta(minutes=0),
        policy=policy,
        now=now_utc
    )
    
    # first slot 11:00 (min notice 2h from 9:00)
    assert slots[0].start.astimezone(IST).hour == 11
    assert slots[0].start.astimezone(IST).minute == 0
    
    # max start time so that start+40 <= 13:30. That is 12:50. But aligned to :00/:15/:30/:45
    # So 12:45 is the last start time.
    assert slots[-1].start.astimezone(IST).hour == 12
    assert slots[-1].start.astimezone(IST).minute == 45
