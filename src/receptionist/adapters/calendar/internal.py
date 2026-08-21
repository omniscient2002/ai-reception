"""No-op calendar sync (doc 07 §22): clinics with no external calendar.

The internal scheduler is already the source of truth, so this adapter does
nothing but return stable synthetic external ids to keep the idempotency
mapping layer uniform.
"""
from receptionist.ports.calendar import (
    BusyBlock,
    CanonicalCalendarEvent,
    ExternalId,
    TimeWindow,
)


class InternalCalendarAdapter:
    async def create_event(self, *, calendar_id: str, event: CanonicalCalendarEvent,
                           idempotency_key: str) -> ExternalId:
        return ExternalId(value=f"internal:{idempotency_key}")

    async def update_event(self, *, calendar_id: str, external_id: str,
                           event: CanonicalCalendarEvent) -> None:
        return None

    async def delete_event(self, *, calendar_id: str, external_id: str) -> None:
        return None

    async def list_busy(self, *, calendar_id: str, window: TimeWindow) -> list[BusyBlock]:
        return []
