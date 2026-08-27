"""Time value objects for the spine (pure — no internal imports)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta


@dataclass(frozen=True)
class TimeWindow:
    """A half-open interval ``[start, end)``, matching Postgres ``tstzrange`` semantics.

    Half-open means ``start`` is included and ``end`` is excluded, so two windows that
    merely touch (``[10,11)`` then ``[11,12)``) do **not** overlap.
    """

    start: datetime
    end: datetime

    def __post_init__(self) -> None:
        if self.start.tzinfo is None or self.end.tzinfo is None:
            raise ValueError("TimeWindow requires timezone-aware datetimes")
        if self.start >= self.end:
            raise ValueError("TimeWindow requires start < end")

    def overlaps(self, other: TimeWindow) -> bool:
        """Two half-open intervals overlap iff ``a.start < b.end and b.start < a.end``."""
        return self.start < other.end and other.start < self.end

    def covers(self, other: TimeWindow) -> bool:
        """True if ``self`` fully contains ``other`` (``self.start <= other.start`` and ``self.end >= other.end``)."""
        return self.start <= other.start and self.end >= other.end

    @property
    def duration(self) -> timedelta:
        return self.end - self.start

    def with_buffers(self, before: timedelta = timedelta(0), after: timedelta = timedelta(0)) -> TimeWindow:
        """Return the window expanded by the given buffers (the *occupied* interval)."""
        return TimeWindow(self.start - before, self.end + after)
