"""Phase 6 tests + red-team: delivery state machine + provider normalization."""

from __future__ import annotations

import pytest

from frontoffice.application.providers import (
    normalize_email_status,
    normalize_sms_status,
    normalize_whatsapp_status,
)
from frontoffice.domain.delivery import (
    DeliveryState,
    DeliveryStatus,
    IllegalDeliveryTransition,
    is_confirmed,
)

# --- normal lifecycle ---

def test_normal_lifecycle() -> None:
    s = DeliveryState()  # REQUESTED
    s = s.apply(DeliveryStatus.ACCEPTED)
    assert s.confirmed is False
    s = s.apply(DeliveryStatus.SENT)
    assert s.confirmed is False
    s = s.apply(DeliveryStatus.DELIVERED)
    assert s.confirmed is True
    s = s.apply(DeliveryStatus.READ)
    assert s.status is DeliveryStatus.READ and s.is_terminal


def test_accepted_is_not_delivered() -> None:
    assert is_confirmed(DeliveryStatus.ACCEPTED) is False
    assert is_confirmed(DeliveryStatus.SENT) is False
    assert is_confirmed(DeliveryStatus.DELIVERED) is True
    assert is_confirmed(DeliveryStatus.READ) is True


def test_accepted_to_delivered_allowed_where_provider_omits_sent() -> None:
    s = DeliveryState().apply(DeliveryStatus.ACCEPTED).apply(DeliveryStatus.DELIVERED)
    assert s.confirmed is True


# --- regression / stale / contradictory ---

def test_stale_sent_after_delivered_rejected() -> None:
    s = DeliveryState().apply(DeliveryStatus.ACCEPTED).apply(DeliveryStatus.DELIVERED)
    with pytest.raises(IllegalDeliveryTransition):
        s.apply(DeliveryStatus.SENT)


def test_failed_after_delivered_rejected() -> None:
    s = DeliveryState().apply(DeliveryStatus.ACCEPTED).apply(DeliveryStatus.DELIVERED)
    with pytest.raises(IllegalDeliveryTransition):
        s.apply(DeliveryStatus.FAILED)


def test_read_after_failed_rejected() -> None:
    s = DeliveryState().apply(DeliveryStatus.FAILED)
    with pytest.raises(IllegalDeliveryTransition):
        s.apply(DeliveryStatus.DELIVERED)


def test_requested_directly_to_read_rejected() -> None:
    with pytest.raises(IllegalDeliveryTransition):
        DeliveryState().apply(DeliveryStatus.READ)


def test_unknown_resolves_to_terminal() -> None:
    s = DeliveryState().apply(DeliveryStatus.UNKNOWN)
    assert s.apply(DeliveryStatus.DELIVERED).confirmed is True
    assert DeliveryState().apply(DeliveryStatus.UNKNOWN).apply(DeliveryStatus.FAILED).is_terminal


def test_unknown_cannot_regress_to_requested() -> None:
    with pytest.raises(IllegalDeliveryTransition):
        DeliveryState().apply(DeliveryStatus.UNKNOWN).apply(DeliveryStatus.REQUESTED)


# --- provider normalization ---

def test_normalize_whatsapp() -> None:
    assert normalize_whatsapp_status("sent") is DeliveryStatus.SENT
    assert normalize_whatsapp_status("delivered") is DeliveryStatus.DELIVERED
    assert normalize_whatsapp_status("read") is DeliveryStatus.READ
    assert normalize_whatsapp_status("failed") is DeliveryStatus.FAILED
    assert normalize_whatsapp_status("bogus") is DeliveryStatus.UNKNOWN


def test_normalize_email() -> None:
    assert normalize_email_status(["SEND", "DELIVERY"]) is DeliveryStatus.DELIVERED
    assert normalize_email_status(["SEND"]) is DeliveryStatus.SENT
    assert normalize_email_status(["SEND", "BOUNCE"]) is DeliveryStatus.FAILED
    assert normalize_email_status(["COMPLAINT"]) is DeliveryStatus.FAILED
    assert normalize_email_status([]) is DeliveryStatus.UNKNOWN


def test_normalize_sms() -> None:
    assert normalize_sms_status("sent") is DeliveryStatus.SENT
    assert normalize_sms_status("delivered") is DeliveryStatus.DELIVERED
    assert normalize_sms_status("undelivered") is DeliveryStatus.FAILED
    assert normalize_sms_status("queued") is DeliveryStatus.ACCEPTED
