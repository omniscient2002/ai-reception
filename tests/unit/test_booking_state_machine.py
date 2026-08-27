"""Unit tests for the Booking aggregate state machine and time windows."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest

from spine.domain.booking import Booking, BookingStatus
from spine.domain.errors import IllegalTransition
from spine.domain.time import TimeWindow


def _utc(day: int, hour: int) -> datetime:
    return datetime(2026, 8, day, hour, tzinfo=UTC)


def _booking(resource_id: uuid4 | None = None, start: int = 10, end: int = 11) -> Booking:
    return Booking(
        tenant_id=uuid4(),
        resource_id=resource_id or uuid4(),
        window=TimeWindow(_utc(1, start), _utc(1, end)),
    )


# --- TimeWindow -------------------------------------------------------------


def test_timewindow_requires_timezone_aware() -> None:
    with pytest.raises(ValueError):
        TimeWindow(datetime(2026, 8, 27, 10), datetime(2026, 8, 27, 11))  # naive


def test_timewindow_requires_start_before_end() -> None:
    with pytest.raises(ValueError):
        TimeWindow(_utc(1, 11), _utc(1, 10))


def test_timewindow_overlap() -> None:
    assert TimeWindow(_utc(1, 10), _utc(1, 11)).overlaps(TimeWindow(_utc(1, 10), _utc(1, 11)))  # identical
    assert TimeWindow(_utc(1, 10), _utc(1, 12)).overlaps(TimeWindow(_utc(1, 11), _utc(1, 13)))  # partial
    assert not TimeWindow(_utc(1, 10), _utc(1, 11)).overlaps(TimeWindow(_utc(1, 11), _utc(1, 12)))  # adjacent


def test_timewindow_with_buffers() -> None:
    w = TimeWindow(_utc(1, 10), _utc(1, 11))
    buffered = w.with_buffers(before=timedelta(minutes=15), after=timedelta(minutes=15))
    assert buffered.start == _utc(1, 9) + timedelta(minutes=45)
    assert buffered.end == _utc(1, 11) + timedelta(minutes=15)


# --- Booking state machine --------------------------------------------------


def test_default_status_is_held() -> None:
    assert _booking().status is BookingStatus.HELD


def test_confirm_sets_code_and_bumps_version() -> None:
    confirmed = _booking().confirm("DM-4F2K")
    assert confirmed.status is BookingStatus.CONFIRMED
    assert confirmed.version == 1
    assert confirmed.confirmation_code == "DM-4F2K"
    assert confirmed.has_confirmation


def test_confirm_requires_held() -> None:
    confirmed = _booking().confirm("DM-4F2K")
    with pytest.raises(IllegalTransition):
        confirmed.confirm("DM-XXXX")  # already confirmed


def test_transition_cannot_reach_confirmed_without_code() -> None:
    with pytest.raises(IllegalTransition):
        _booking().transition(BookingStatus.CONFIRMED)


@pytest.mark.parametrize(
    ("start_status", "to"),
    [
        (BookingStatus.HELD, BookingStatus.CANCELLED),
        (BookingStatus.CONFIRMED, BookingStatus.CHECKED_IN),
        (BookingStatus.CONFIRMED, BookingStatus.CANCELLED),
        (BookingStatus.CONFIRMED, BookingStatus.NO_SHOW),
        (BookingStatus.CHECKED_IN, BookingStatus.COMPLETED),
        (BookingStatus.CHECKED_IN, BookingStatus.NO_SHOW),
    ],
)
def test_legal_transitions(start_status: BookingStatus, to: BookingStatus) -> None:
    b = _booking()
    if start_status is BookingStatus.CONFIRMED:
        b = b.confirm("DM-4F2K")
    elif start_status is BookingStatus.CHECKED_IN:
        b = b.confirm("DM-4F2K").transition(BookingStatus.CHECKED_IN)
    assert b.transition(to).status is to


@pytest.mark.parametrize(
    "to",
    [
        BookingStatus.CHECKED_IN,
        BookingStatus.COMPLETED,
        BookingStatus.NO_SHOW,
    ],
)
def test_illegal_transitions_from_held(to: BookingStatus) -> None:
    with pytest.raises(IllegalTransition):
        _booking().transition(to)


def _terminal_booking(terminal: BookingStatus) -> Booking:
    b = _booking().confirm("DM-4F2K")
    if terminal is BookingStatus.COMPLETED:
        return b.transition(BookingStatus.CHECKED_IN).transition(BookingStatus.COMPLETED)
    if terminal is BookingStatus.CANCELLED:
        return b.transition(BookingStatus.CANCELLED)
    if terminal is BookingStatus.NO_SHOW:
        return b.transition(BookingStatus.NO_SHOW)
    raise AssertionError(f"not terminal: {terminal}")


@pytest.mark.parametrize("terminal", [BookingStatus.COMPLETED, BookingStatus.CANCELLED, BookingStatus.NO_SHOW])
def test_terminal_states_cannot_transition(terminal: BookingStatus) -> None:
    b = _terminal_booking(terminal)
    assert b.is_terminal
    for target in BookingStatus:
        with pytest.raises(IllegalTransition):
            b.transition(target)


def test_version_increments_per_transition() -> None:
    b = _booking().confirm("DM-4F2K").transition(BookingStatus.CHECKED_IN).transition(BookingStatus.COMPLETED)
    assert b.version == 3


# --- Conflict rule (same resource + overlapping window) ----------------------


def test_conflicts_same_resource_overlap() -> None:
    resource = uuid4()
    a = _booking(resource_id=resource, start=10, end=12)
    b = _booking(resource_id=resource, start=11, end=13)
    assert a.conflicts_with(b)


def test_no_conflict_adjacent_windows() -> None:
    resource = uuid4()
    a = _booking(resource_id=resource, start=10, end=11)
    b = _booking(resource_id=resource, start=11, end=12)
    assert not a.conflicts_with(b)


def test_no_conflict_different_resource() -> None:
    a = _booking(resource_id=uuid4(), start=10, end=12)
    b = _booking(resource_id=uuid4(), start=10, end=12)
    assert not a.conflicts_with(b)
