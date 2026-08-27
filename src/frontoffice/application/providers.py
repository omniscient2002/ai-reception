"""Provider status normalization (communications).

Provider-specific status strings/events are normalized to the canonical ``DeliveryStatus`` here
— provider semantics stay out of the domain layer. A normalized status is then applied through
the monotonic ``DeliveryState`` machine.
"""

from __future__ import annotations

from frontoffice.domain.delivery import DeliveryStatus


def normalize_whatsapp_status(status: str) -> DeliveryStatus:
    mapping = {
        "sent": DeliveryStatus.SENT,
        "delivered": DeliveryStatus.DELIVERED,
        "read": DeliveryStatus.READ,
        "failed": DeliveryStatus.FAILED,
    }
    return mapping.get(status, DeliveryStatus.UNKNOWN)


def normalize_email_status(events: list[str]) -> DeliveryStatus:
    """SES event types (SEND/DELIVERY/BOUNCE/COMPLAINT/REJECT) → canonical delivery status."""
    if "DELIVERY" in events:
        return DeliveryStatus.DELIVERED
    if any(t in events for t in ("BOUNCE", "COMPLAINT", "REJECT")):
        return DeliveryStatus.FAILED
    if "SEND" in events:
        return DeliveryStatus.SENT
    return DeliveryStatus.UNKNOWN


def normalize_sms_status(status: str) -> DeliveryStatus:
    mapping = {
        "queued": DeliveryStatus.ACCEPTED,
        "sent": DeliveryStatus.SENT,
        "delivered": DeliveryStatus.DELIVERED,
        "failed": DeliveryStatus.FAILED,
        "undelivered": DeliveryStatus.FAILED,
    }
    return mapping.get(status, DeliveryStatus.UNKNOWN)
