"""Unit tests for the zero-fabrication confirmation gate."""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import uuid4

from spine.application.booking import authoritative_confirmation
from spine.domain.booking import Booking, BookingStatus
from spine.domain.time import TimeWindow


def _window() -> TimeWindow:
    return TimeWindow(datetime(2026, 8, 27, 10, tzinfo=UTC), datetime(2026, 8, 27, 11, tzinfo=UTC))


def test_no_booking_is_not_confirmation() -> None:
    assert "confirmed" not in authoritative_confirmation(None).lower()


def test_held_booking_is_not_confirmation() -> None:
    held = Booking(tenant_id=uuid4(), resource_id=uuid4(), window=_window())
    assert "confirmed" not in authoritative_confirmation(held).lower()


def test_confirmed_without_code_is_not_confirmation() -> None:
    no_code = Booking(
        tenant_id=uuid4(), resource_id=uuid4(), window=_window(),
        status=BookingStatus.CONFIRMED, confirmation_code=None,
    )
    assert "confirmed" not in authoritative_confirmation(no_code).lower()


def test_confirmed_with_code_is_confirmation() -> None:
    confirmed = Booking(tenant_id=uuid4(), resource_id=uuid4(), window=_window()).confirm("DM-ABC123")
    reply = authoritative_confirmation(confirmed)
    assert "confirmed" in reply.lower()
    assert "DM-ABC123" in reply
