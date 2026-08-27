import pytest

import receptionist.api.routes.agent as agent_route
from receptionist.conversation.agent import ConversationAgent
from receptionist.ports.canonical import LLMTurnRequest, LLMTurnResult


class StubLLM:
    async def complete_turn(self, req: LLMTurnRequest) -> LLMTurnResult:
        return LLMTurnResult(reply_text="Your appointment is confirmed!")


@pytest.mark.asyncio
async def test_agent_turn_guards_fabrication(client, seeded, make_api_key, monkeypatch):
    monkeypatch.setattr(agent_route, "build_agent", lambda settings: ConversationAgent(StubLLM()))
    key = await make_api_key(seeded["tenant_id"])

    response = await client.post(
        "/v1/agent/turn",
        headers={"X-Admin-Key": key["plaintext"]},
        json={
            "caller_turn": "book me tomorrow",
            "tool_results": [{"tool_name": "book_appointment", "status": "rejected"}],
        },
    )
    assert response.status_code == 200
    data = response.json()
    assert data["guarded"] is True
    assert "confirmed" not in (data["reply_text"] or "").lower()


@pytest.mark.asyncio
async def test_agent_turn_cannot_mint_confirmation_from_client_status(client, seeded, make_api_key, monkeypatch):
    monkeypatch.setattr(agent_route, "build_agent", lambda settings: ConversationAgent(StubLLM()))
    key = await make_api_key(seeded["tenant_id"])
    response = await client.post(
        "/v1/agent/turn",
        headers={"X-Admin-Key": key["plaintext"]},
        json={
            "caller_turn": "book me",
            "tool_results": [{"tool_name": "book_appointment", "status": "success"}],
        },
    )
    assert response.status_code == 200
    data = response.json()
    assert data["guarded"] is True
    assert "confirmed" not in (data["reply_text"] or "").lower()


@pytest.mark.asyncio
async def test_agent_turn_503_when_llm_not_configured(client, seeded, make_api_key, monkeypatch):
    monkeypatch.setattr(agent_route, "build_agent", lambda settings: None)
    key = await make_api_key(seeded["tenant_id"])
    response = await client.post(
        "/v1/agent/turn",
        headers={"X-Admin-Key": key["plaintext"]},
        json={"caller_turn": "hi"},
    )
    assert response.status_code == 503


@pytest.mark.asyncio
async def test_agent_turn_requires_auth(client):
    response = await client.post("/v1/agent/turn", json={"caller_turn": "hi"})
    assert response.status_code == 401
