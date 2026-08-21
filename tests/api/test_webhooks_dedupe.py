import uuid

import pytest
from sqlalchemy import func, select

from receptionist.config import get_settings
from receptionist.infrastructure.db.models import WebhookInbox


@pytest.mark.asyncio
async def test_duplicate_webhook_is_persisted_once(client, session):
    secret = get_settings().vapi_webhook_secret.get_secret_value()
    marker = uuid.uuid4().hex
    payload = {"message": {"type": "assistant-request", "dedupeMarker": marker}}
    headers = {"Authorization": f"Bearer {secret}"}
    first = await client.post("/webhooks/vapi", headers=headers, json=payload)
    second = await client.post("/webhooks/vapi", headers=headers, json=payload)
    assert first.status_code == second.status_code == 200
    count = (await session.execute(
        select(func.count()).select_from(WebhookInbox).where(WebhookInbox.raw_body.contains(marker))
    )).scalar_one()
    assert count == 1
