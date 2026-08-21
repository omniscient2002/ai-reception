import uuid

import pytest
from sqlalchemy import select

from receptionist.config import get_settings
from receptionist.infrastructure.db import engine as db_engine
from receptionist.infrastructure.db.models import Call, OutboxEvent


def _headers() -> dict[str, str]:
    secret = get_settings().vapi_webhook_secret.get_secret_value()
    return {"Authorization": f"Bearer {secret}"}


def _status_payload(call_id: str, status: str) -> dict:
    return {
        "message": {
            "type": "status-update",
            "status": status,
            "call": {
                "id": call_id,
                "phoneNumber": {"number": "+14055550100"},
                "customer": {"number": "+919000000002"},
            },
        }
    }


def _end_payload(call_id: str) -> dict:
    return {
        "message": {
            "type": "end-of-call-report",
            "transcript": "hello world",
            "call": {
                "id": call_id,
                "phoneNumber": {"number": "+14055550100"},
                "customer": {"number": "+919000000002"},
            },
        }
    }


async def _call_status(call_id: str) -> str | None:
    async with db_engine.async_session_factory() as session:
        call = (await session.execute(select(Call).where(Call.provider_call_id == call_id))).scalars().first()
        return call.status if call else None


@pytest.mark.asyncio
async def test_unknown_status_maps_to_active_not_500(client, seeded):
    call_id = f"status-{uuid.uuid4().hex[:8]}"
    response = await client.post(
        "/webhooks/vapi", headers=_headers(), json=_status_payload(call_id, "some-brand-new-provider-state")
    )
    assert response.status_code == 200
    assert await _call_status(call_id) == "ACTIVE"


@pytest.mark.asyncio
async def test_known_status_maps_to_canonical(client, seeded):
    call_id = f"status-{uuid.uuid4().hex[:8]}"
    first = await client.post("/webhooks/vapi", headers=_headers(), json=_status_payload(call_id, "ringing"))
    assert first.status_code == 200
    assert await _call_status(call_id) == "RINGING"
    second = await client.post("/webhooks/vapi", headers=_headers(), json=_status_payload(call_id, "ended"))
    assert second.status_code == 200
    assert await _call_status(call_id) == "ENDED"


@pytest.mark.asyncio
async def test_end_of_call_emits_metering_event(client, seeded):
    call_id = f"status-{uuid.uuid4().hex[:8]}"
    await client.post("/webhooks/vapi", headers=_headers(), json=_status_payload(call_id, "started"))
    response = await client.post("/webhooks/vapi", headers=_headers(), json=_end_payload(call_id))
    assert response.status_code == 200
    persisted_call_id = await _call_id(call_id)
    async with db_engine.async_session_factory() as session:
        event = (await session.execute(select(OutboxEvent).where(
            OutboxEvent.type == "CallEnded@v1", OutboxEvent.dedupe_key == f"call:{persisted_call_id}:ended",
        ))).scalars().first()
        assert event is not None
        assert event.payload["duration_seconds"] >= 0


async def _call_id(call_id: str) -> str:
    async with db_engine.async_session_factory() as session:
        call = (await session.execute(select(Call).where(Call.provider_call_id == call_id))).scalars().first()
        return str(call.id)
