import secrets
from datetime import datetime, timedelta

from receptionist.domain.errors import (
    CancellationWindowExpired,
    OnHoliday,
    OutsideWorkingHours,
    TooFarAhead,
    TooSoon,
)
from receptionist.domain.intervals import Interval
from receptionist.domain.scheduling import BookingPolicy


def assert_bookable(*, policy: BookingPolicy, now: datetime, start: datetime, duration: timedelta, work_windows: list[Interval], blocks: list[Interval]) -> None:
    if start < now + policy.min_notice:
        raise TooSoon()
    if start > now + policy.max_advance:
        raise TooFarAhead()
        
    # Check if falls on holiday
    for block in blocks:
        if block.overlaps(Interval(start, start + duration)):
            raise OnHoliday()
            
    # Check if falls outside working hours
    fits = False
    for window in work_windows:
        if window.contains(Interval(start, start + duration)):
            fits = True
            break
    if not fits:
        raise OutsideWorkingHours()

def assert_cancellable(*, now: datetime, start: datetime, window: timedelta) -> None:
    if now > start - window:
        raise CancellationWindowExpired()

def make_confirmation_code() -> str:
    charset = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"
    suffix = "".join(secrets.choice(charset) for _ in range(6))
    return f"SC-{suffix}"
