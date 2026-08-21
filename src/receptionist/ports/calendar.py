"""Calendar provider port (doc 07 §22).

External calendars are *sync targets*, never the booking authority. The
internal scheduler stays the source of truth; these adapters only mirror
appointments out (and optionally report busy blocks in).
"""
from dataclasses import dataclass
from datetime import datetime
from typing import Protocol


@dataclass(frozen=True)
class TimeWindow:
    start: datetime
    end: datetime


@dataclass(frozen=True)
class BusyBlock:
    start: datetime
    end: datetime


@dataclass(frozen=True)
class CanonicalCalendarEvent:
    summary: str
    start: datetime
    end: datetime
    timezone: str
    description: str | None = None


@dataclass(frozen=True)
class ExternalId:
    value: str


class CalendarProvider(Protocol):
    async def create_event(self, *, calendar_id: str, event: CanonicalCalendarEvent,
                           idempotency_key: str) -> ExternalId:
        ...

    async def update_event(self, *, calendar_id: str, external_id: str,
                           event: CanonicalCalendarEvent) -> None:
        ...

    async def delete_event(self, *, calendar_id: str, external_id: str) -> None:
        ...

    async def list_busy(self, *, calendar_id: str, window: TimeWindow) -> list[BusyBlock]:
        ...
