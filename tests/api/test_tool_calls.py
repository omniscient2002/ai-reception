import pytest

from receptionist.config import get_settings


@pytest.mark.asyncio
async def test_assistant_request_returns_registered_tools(client):
    settings = get_settings()
    response = await client.post(
        "/webhooks/vapi",
        headers={"Authorization": f"Bearer {settings.vapi_webhook_secret.get_secret_value()}"},
        json={"message": {"type": "assistant-request"}},
    )
    assert response.status_code == 200
    body = response.json()
    names = {item["function"]["name"] for item in body["model"]["tools"]}
    assert len(names) == 9
    assert "book_appointment" in names
