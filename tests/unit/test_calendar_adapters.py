from datetime import UTC, datetime, timedelta

import httpx
import pytest
import respx

from receptionist.adapters.calendar.google_calendar import GoogleCalendarAdapter
from receptionist.adapters.calendar.internal import InternalCalendarAdapter
from receptionist.adapters.calendar.microsoft_graph import MicrosoftGraphAdapter
from receptionist.ports.calendar import CanonicalCalendarEvent, TimeWindow
from receptionist.ports.canonical import PermanentError, RetryableError

TEST_TOKEN = "test-token"


def _event() -> CanonicalCalendarEvent:
    start = datetime(2026, 8, 21, 10, 0, tzinfo=UTC)
    return CanonicalCalendarEvent(
        summary="Dental Cleaning — Dr. Mehta",
        start=start, end=start + timedelta(minutes=30),
        timezone="Asia/Kolkata", description="Patient: John",
    )


@pytest.mark.asyncio
async def test_google_create_event_returns_external_id():
    with respx.mock as mock:
        mock.post("https://www.googleapis.com/calendar/v3/calendars/cal1/events").mock(
            return_value=httpx.Response(200, json={"id": "evt-123"})
        )
        adapter = GoogleCalendarAdapter(access_token=TEST_TOKEN)
        external = await adapter.create_event(calendar_id="cal1", event=_event(), idempotency_key="k1")
    assert external.value == "evt-123"


@pytest.mark.asyncio
async def test_google_create_event_retryable_on_5xx():
    with respx.mock as mock:
        mock.post("https://www.googleapis.com/calendar/v3/calendars/cal1/events").mock(
            return_value=httpx.Response(503, json={})
        )
        adapter = GoogleCalendarAdapter(access_token=TEST_TOKEN)
        with pytest.raises(RetryableError):
            await adapter.create_event(calendar_id="cal1", event=_event(), idempotency_key="k1")


@pytest.mark.asyncio
async def test_google_create_event_permanent_on_4xx():
    with respx.mock as mock:
        mock.post("https://www.googleapis.com/calendar/v3/calendars/cal1/events").mock(
            return_value=httpx.Response(403, json={})
        )
        adapter = GoogleCalendarAdapter(access_token=TEST_TOKEN)
        with pytest.raises(PermanentError):
            await adapter.create_event(calendar_id="cal1", event=_event(), idempotency_key="k1")


@pytest.mark.asyncio
async def test_google_delete_event_404_is_success():
    with respx.mock as mock:
        mock.delete("https://www.googleapis.com/calendar/v3/calendars/cal1/events/evt-1").mock(
            return_value=httpx.Response(404, json={})
        )
        adapter = GoogleCalendarAdapter(access_token=TEST_TOKEN)
        await adapter.delete_event(calendar_id="cal1", external_id="evt-1")


@pytest.mark.asyncio
async def test_google_list_busy_parses_blocks():
    start = "2026-08-21T10:00:00+05:30"
    end = "2026-08-21T10:30:00+05:30"
    with respx.mock as mock:
        mock.post("https://www.googleapis.com/calendar/v3/freeBusy").mock(
            return_value=httpx.Response(200, json={"calendars": {"cal1": {"busy": [{"start": start, "end": end}]}}})
        )
        adapter = GoogleCalendarAdapter(access_token=TEST_TOKEN)
        window = TimeWindow(start=datetime(2026, 8, 21, 0, 0, tzinfo=UTC), end=datetime(2026, 8, 22, 0, 0, tzinfo=UTC))
        blocks = await adapter.list_busy(calendar_id="cal1", window=window)
    assert len(blocks) == 1
    assert blocks[0].start.tzinfo is not None


@pytest.mark.asyncio
async def test_microsoft_create_event_returns_external_id():
    with respx.mock as mock:
        mock.post("https://graph.microsoft.com/v1.0/me/calendars/cal1/events").mock(
            return_value=httpx.Response(201, json={"id": "ms-evt-1"})
        )
        adapter = MicrosoftGraphAdapter(access_token=TEST_TOKEN)
        external = await adapter.create_event(calendar_id="cal1", event=_event(), idempotency_key="k1")
    assert external.value == "ms-evt-1"


@pytest.mark.asyncio
async def test_microsoft_update_and_delete():
    with respx.mock as mock:
        mock.patch("https://graph.microsoft.com/v1.0/me/calendars/cal1/events/ms-evt-1").mock(
            return_value=httpx.Response(200, json={})
        )
        mock.delete("https://graph.microsoft.com/v1.0/me/calendars/cal1/events/ms-evt-1").mock(
            return_value=httpx.Response(204)
        )
        adapter = MicrosoftGraphAdapter(access_token=TEST_TOKEN)
        await adapter.update_event(calendar_id="cal1", external_id="ms-evt-1", event=_event())
        await adapter.delete_event(calendar_id="cal1", external_id="ms-evt-1")


@pytest.mark.asyncio
async def test_internal_adapter_is_stable_noop():
    adapter = InternalCalendarAdapter()
    external = await adapter.create_event(calendar_id="x", event=_event(), idempotency_key="k1")
    again = await adapter.create_event(calendar_id="x", event=_event(), idempotency_key="k1")
    assert external.value == "internal:k1"
    assert external.value == again.value
    await adapter.update_event(calendar_id="x", external_id=external.value, event=_event())
    await adapter.delete_event(calendar_id="x", external_id=external.value)
    assert await adapter.list_busy(calendar_id="x", window=TimeWindow(
        start=datetime(2026, 8, 21, tzinfo=UTC), end=datetime(2026, 8, 22, tzinfo=UTC),
    )) == []
