from dataclasses import dataclass
from datetime import date, datetime, time
from typing import Self
from zoneinfo import ZoneInfo


@dataclass(frozen=True, order=True)
class Interval:
    start: datetime
    end: datetime

    def __post_init__(self) -> None:
        if self.end <= self.start:
            raise ValueError(f"Interval end {self.end} must be strictly after start {self.start}")
        if self.start.tzinfo is None or self.end.tzinfo is None:
            raise ValueError("Intervals must be tz-aware")

    def overlaps(self, other: Self) -> bool:
        return self.start < other.end and other.start < self.end

    def contains(self, other: Self) -> bool:
        return self.start <= other.start and self.end >= other.end

    def contains_interval(self, other: Self) -> bool:
        return self.contains(other)

def subtract(windows: list[Interval], blocks: list[Interval]) -> list[Interval]:
    if not windows:
        return []
    if not blocks:
        return sorted(windows)
    
    sorted_blocks = sorted(blocks)
    result = []
    
    for window in sorted(windows):
        current_start = window.start
        for block in sorted_blocks:
            if block.overlaps(Interval(current_start, window.end)):
                if current_start < block.start:
                    result.append(Interval(current_start, block.start))
                current_start = max(current_start, block.end)
                if current_start >= window.end:
                    break
        if current_start < window.end:
            result.append(Interval(current_start, window.end))
            
    return sorted(result)

def to_utc(local_date: date, local_time: time, tz: ZoneInfo) -> datetime:
    return datetime.combine(local_date, local_time).replace(tzinfo=tz).astimezone(ZoneInfo("UTC"))

def slot_range(start_utc: datetime, duration_min: int, buffer_after_min: int) -> tuple[datetime, datetime]:
    from datetime import timedelta
    duration = timedelta(minutes=duration_min)
    end_utc = start_utc + duration
    return start_utc, end_utc
