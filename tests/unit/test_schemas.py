import uuid
from datetime import UTC, datetime

import pytest

from receptionist.conversation.tools.schemas import BookAppointmentArgs


def _args(start_at: datetime) -> dict:
    return {
        "service_id": uuid.uuid4(),
        "doctor_id": uuid.uuid4(),
        "start_at": start_at,
        "slot_hold_token": "hold-token",
        "customer_name": "Test Patient",
    }


def test_book_appointment_requires_timezone():
    with pytest.raises(ValueError, match="must include a timezone"):
        BookAppointmentArgs.model_validate(_args(datetime(2026, 8, 20, 11, 0)))


def test_book_appointment_accepts_offer_utc():
    args = BookAppointmentArgs.model_validate(_args(datetime(2026, 8, 20, 5, 30, tzinfo=UTC)))
    assert args.start_at.tzinfo is not None
