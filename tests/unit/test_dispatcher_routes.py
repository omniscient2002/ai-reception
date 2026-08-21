from receptionist.infrastructure.outbox.dispatcher import OUTBOX_ROUTES


def test_booking_fans_out_to_notification_and_calendar():
    assert OUTBOX_ROUTES["AppointmentBooked@v1"] == ["send_notification", "calendar_sync"]
    assert OUTBOX_ROUTES["AppointmentRescheduled@v1"] == ["send_notification", "calendar_sync"]


def test_cancellation_only_syncs_calendar():
    assert OUTBOX_ROUTES["AppointmentCancelled@v1"] == ["calendar_sync"]


def test_confirmation_request_only_notifies():
    assert OUTBOX_ROUTES["AppointmentConfirmationRequested@v1"] == ["send_notification"]
