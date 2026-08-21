import hashlib
import hmac

from receptionist.adapters.billing.razorpay import RazorpayAdapter

SECRET = "razorpay-test-secret"


def _sign(raw_body: bytes) -> str:
    return hmac.new(SECRET.encode(), raw_body, hashlib.sha256).hexdigest()


def _adapter() -> RazorpayAdapter:
    return RazorpayAdapter(webhook_secret=SECRET)


def test_verify_signature_accepts_valid():
    body = b'{"event":"subscription.activated"}'
    assert _adapter().verify_signature(body, _sign(body)) is True


def test_verify_signature_rejects_tampered():
    body = b'{"event":"subscription.activated"}'
    assert _adapter().verify_signature(b'{"event":"subscription.halted"}', _sign(body)) is False


def test_parse_subscription_event():
    payload = {
        "event": "subscription.activated",
        "payload": {
            "subscription": {
                "entity": "subscription", "id": "sub_123", "customer_id": "cust_1",
                "plan_id": "plan_starter", "notes": {"tenant_id": "t-1"},
            }
        },
    }
    event = _adapter().parse_event(payload, event_id="evt-1")
    assert event.event_type == "subscription.activated"
    assert event.provider_event_id == "evt-1"
    assert event.subscription_id == "sub_123"
    assert event.customer_id == "cust_1"
    assert event.plan_id == "plan_starter"
    assert event.notes == {"tenant_id": "t-1"}


def test_parse_invoice_paid_event():
    payload = {
        "event": "invoice.paid",
        "payload": {
            "invoice": {"entity": "invoice", "id": "inv_1", "subscription_id": "sub_123", "amount": 10000}
        },
    }
    event = _adapter().parse_event(payload, event_id="evt-2")
    assert event.event_type == "invoice.paid"
    assert event.invoice_id == "inv_1"
    assert event.subscription_id == "sub_123"
    assert event.amount_paise == 10000


def test_parse_unknown_event_is_passthrough():
    payload = {"event": "payment.captured", "payload": {"payment": {"id": "pay_1"}}}
    event = _adapter().parse_event(payload, event_id="evt-3")
    assert event.event_type == "payment.captured"
    assert event.subscription_id is None
