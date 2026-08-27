"""Unit tests for effect identity, intent, and result types."""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import uuid4

from spine.domain.effects import (
    DEFAULT_MANIFEST,
    EffectDefinition,
    EffectId,
    EffectIntent,
)


def test_effect_id_deterministic_by_event_and_type() -> None:
    event_id = uuid4()
    a = EffectId(event_id, "calendar.sync")
    b = EffectId(event_id, "calendar.sync")
    assert a.key == b.key
    assert EffectId(event_id, "whatsapp.send").key != a.key  # different effect type
    assert EffectId(uuid4(), "calendar.sync").key != a.key   # different event


def test_retry_uses_same_effect_identity() -> None:
    event_id = uuid4()
    assert EffectId(event_id, "calendar.sync").key == EffectId(event_id, "calendar.sync").key


def test_intent_provider_idempotency_key_is_stable_and_provider_scoped() -> None:
    event_id = uuid4()
    tenant_id = uuid4()
    now = datetime.now(UTC)
    cal = EffectIntent.derive(event_id=event_id, event_type="BookingCreated",
                              tenant_id=tenant_id, payload={"x": 1},
                              definition=EffectDefinition("calendar.sync", "calendar"), now=now)
    email = EffectIntent.derive(event_id=event_id, event_type="BookingCreated",
                                tenant_id=tenant_id, payload={"x": 1},
                                definition=EffectDefinition("email.send", "email"), now=now)

    # same effect + provider + tenant → same provider idempotency key
    cal2 = EffectIntent.derive(event_id=event_id, event_type="BookingCreated",
                               tenant_id=tenant_id, payload={"x": 1},
                               definition=EffectDefinition("calendar.sync", "calendar"), now=now)
    assert cal.provider_idempotency_key == cal2.provider_idempotency_key

    # different effect type → different provider idempotency key
    assert cal.provider_idempotency_key != email.provider_idempotency_key


def test_manifest_has_multiple_effects_for_booking() -> None:
    effects = DEFAULT_MANIFEST["BookingCreated"]
    assert {e.effect_type for e in effects} == {"calendar.sync", "whatsapp.send", "email.send"}


def test_derive_never_reads_account_id_from_payload() -> None:
    """The account id is resolved server-side; a payload ``account_id`` is never trusted."""
    event_id = uuid4()
    tenant_id = uuid4()
    now = datetime.now(UTC)
    intent = EffectIntent.derive(
        event_id=event_id, event_type="BookingCreated", tenant_id=tenant_id,
        payload={"account_id": "attacker-acct"},
        definition=EffectDefinition("calendar.sync", "calendar"), now=now,
    )
    assert intent.account_id is None  # payload account_id is NOT trusted


def test_calendar_capability_declaration_matches_adapter() -> None:
    from spine.domain.effects import (
        IdempotencyLevel,
        LookupKeyKind,
        ReconciliationLevel,
        capabilities_for,
    )

    cap = capabilities_for("calendar", "calendar.sync")
    assert cap is not None
    assert cap.idempotency is IdempotencyLevel.PARTIAL
    assert cap.reconciliation is ReconciliationLevel.STRONG
    assert cap.lookup_key is LookupKeyKind.CLIENT_DERIVED
    assert cap.async_acceptance is False


def test_whatsapp_capability_declaration_matches_adapter() -> None:
    from spine.domain.effects import (
        IdempotencyLevel,
        LookupKeyKind,
        ReconciliationLevel,
        capabilities_for,
    )

    cap = capabilities_for("whatsapp", "whatsapp.send")
    assert cap is not None
    assert cap.idempotency is IdempotencyLevel.NONE
    assert cap.reconciliation is ReconciliationLevel.NONE
    assert cap.lookup_key is LookupKeyKind.SERVER_DERIVED
    assert cap.async_acceptance is True


def test_ses_capability_declaration_matches_adapter() -> None:
    from spine.domain.effects import (
        IdempotencyLevel,
        LookupKeyKind,
        ReconciliationLevel,
        capabilities_for,
    )

    cap = capabilities_for("email", "email.send")
    assert cap is not None
    assert cap.idempotency is IdempotencyLevel.NONE
    assert cap.reconciliation is ReconciliationLevel.PARTIAL
    assert cap.lookup_key is LookupKeyKind.SERVER_DERIVED
    assert cap.async_acceptance is True


def test_razorpay_capability_declaration_matches_adapter() -> None:
    from spine.domain.effects import (
        IdempotencyLevel,
        LookupKeyKind,
        ReconciliationLevel,
        capabilities_for,
    )

    cap = capabilities_for("razorpay", "payment.request")
    assert cap is not None
    assert cap.idempotency is IdempotencyLevel.PARTIAL
    assert cap.reconciliation is ReconciliationLevel.STRONG
    assert cap.lookup_key is LookupKeyKind.CLIENT_DERIVED
    assert cap.async_acceptance is True
