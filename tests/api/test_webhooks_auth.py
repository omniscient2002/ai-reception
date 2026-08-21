import pytest


@pytest.mark.asyncio
async def test_webhooks_auth(client):
    response = await client.post("/webhooks/vapi", json={"message": {"type": "assistant-request"}})
    assert response.status_code == 401
