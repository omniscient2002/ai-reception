import hashlib
import json

from fastapi import APIRouter, HTTPException, Request
from sqlalchemy import select

from receptionist import telemetry
from receptionist.adapters.billing.razorpay import RazorpayAdapter
from receptionist.api.deps import rate_limiter_dependency, session_factory, settings_dependency
from receptionist.application import billing_service
from receptionist.application.security_events import record_security_event
from receptionist.infrastructure.db.models import ProcessedEvent, WebhookInbox

router = APIRouter(prefix="/webhooks/razorpay", tags=["razorpay"])

CONSUMER = "razorpay_webhook"


def _client_ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


@router.post("")
async def razorpay_webhook(request: Request) -> dict[str, object]:
    settings = settings_dependency()
    if settings.razorpay_webhook_secret is None:
        raise HTTPException(status_code=404, detail="billing webhook not configured")

    ip = _client_ip(request)
    limiter = rate_limiter_dependency()
    try:
        allowed = await limiter.allow("webhook:razorpay", ip, settings.webhook_rate_limit_per_minute)
    finally:
        await limiter._redis.close()
    if not allowed:
        raise HTTPException(status_code=429, detail="rate limit exceeded")

    raw = await request.body()
    signature = request.headers.get("X-Razorpay-Signature", "")
    adapter = RazorpayAdapter(webhook_secret=settings.razorpay_webhook_secret.get_secret_value())
    if not adapter.verify_signature(raw, signature):
        telemetry.webhook_failures_total.add(1, {"provider": "razorpay", "code": "auth"})
        async with session_factory()() as session:
            record_security_event(
                session, kind="webhook_auth_failure", source_ip=ip,
                detail={"provider": "razorpay", "path": str(request.url.path)},
            )
            await session.commit()
        raise HTTPException(status_code=401, detail="unauthorized")

    try:
        body = json.loads(raw)
    except (ValueError, UnicodeDecodeError) as exc:
        raise HTTPException(status_code=400, detail="invalid payload") from exc

    event_id = request.headers.get("X-Razorpay-Event-Id") or hashlib.sha256(raw).hexdigest()
    raw_text = raw.decode("utf-8", "replace")

    async with session_factory()() as session:
        duplicate = (await session.execute(select(WebhookInbox.id).where(
            WebhookInbox.provider == "razorpay", WebhookInbox.raw_body == raw_text,
        ).limit(1))).scalar_one_or_none()
        if duplicate is None:
            session.add(WebhookInbox(
                provider="razorpay", headers=dict(request.headers), raw_body=raw_text, verified=True,
            ))

        already = (await session.execute(select(ProcessedEvent).where(
            ProcessedEvent.consumer == CONSUMER, ProcessedEvent.dedupe_key == event_id,
        ))).scalars().first()
        if already is not None:
            await session.commit()
            return {"ok": True, "replayed": True}

        event = adapter.parse_event(body, event_id=event_id)
        await billing_service.apply_event(session, event)
        session.add(ProcessedEvent(consumer=CONSUMER, dedupe_key=event_id))
        await session.commit()
        return {"ok": True}
