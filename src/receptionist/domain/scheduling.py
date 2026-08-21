from dataclasses import dataclass
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from receptionist.domain.intervals import Interval, subtract


@dataclass(frozen=True)
class BookingPolicy:
    min_notice: timedelta
    max_advance: timedelta
    granularity: timedelta

@dataclass(frozen=True)
class Slot:
    start: datetime
    end: datetime

def compute_slots(
    *,
    work_windows: list[Interval],
    blocks: list[Interval],
    existing: list[Interval],
    duration: timedelta,
    buffer_after: timedelta,
    buffer_before: timedelta,
    policy: BookingPolicy,
    now: datetime,
    timezone_name: str = "Asia/Kolkata",
) -> list[Slot]:
    free = subtract(work_windows, blocks)
    free = subtract(free, existing)
    
    candidates = []
    local_tz = ZoneInfo(timezone_name)
    
    # Generate candidate starts aligned to IST granularity
    for window in free:
        # start at the beginning of the window, aligned to next granularity boundary
        start = window.start
        start_ist = start.astimezone(local_tz)
        minutes = start_ist.minute
        granularity_min = policy.granularity.total_seconds() // 60
        remainder = minutes % granularity_min
        if remainder != 0:
            start_ist += timedelta(minutes=granularity_min - remainder)
            start_ist = start_ist.replace(second=0, microsecond=0)
            start = start_ist.astimezone(ZoneInfo("UTC"))
            
        while start < window.end:
            candidate_interval = Interval(start - buffer_before, start + duration + buffer_after)
            
            # Fits in single window
            if window.contains(candidate_interval):
                if now + policy.min_notice <= start <= now + policy.max_advance:
                    candidates.append(Slot(start=start, end=start + duration))
            
            start += policy.granularity
            
    return sorted(candidates, key=lambda s: s.start)
