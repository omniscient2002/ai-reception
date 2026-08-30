import json

import httpx
import pytest
import respx

from receptionist.adapters.llm.gemini import GeminiAdapter
from receptionist.adapters.llm.openai import OpenAIAdapter
from receptionist.ports.canonical import (
    LLMTurnRequest,
    ProviderUnavailableError,
    RateLimitedError,
    UnauthorizedError,
)


def _req() -> LLMTurnRequest:
    return LLMTurnRequest(
        system_policy="You are a receptionist.",
        caller_turn="book me tomorrow",
        tools=[{"name": "book_appointment", "description": "book", "parameters": {"type": "object"}}],
    )


@pytest.mark.asyncio
async def test_gemini_text_reply():
    with respx.mock as mock:
        mock.post("https://generativelanguage.googleapis.com/v1beta/models/gemini-3.6-flash:generateContent").mock(
            return_value=httpx.Response(200, json={
                "candidates": [{"content": {"parts": [{"text": "Sure!"}]}}],
                "usageMetadata": {"promptTokenCount": 10, "candidatesTokenCount": 3},
            })
        )
        result = await GeminiAdapter(api_key="k").complete_turn(_req())
    assert result.reply_text == "Sure!"
    assert result.tool_calls == []
    assert result.usage is not None and result.usage.input_tokens == 10


@pytest.mark.asyncio
async def test_gemini_tool_call():
    with respx.mock as mock:
        mock.post("https://generativelanguage.googleapis.com/v1beta/models/gemini-3.6-flash:generateContent").mock(
            return_value=httpx.Response(200, json={
                "candidates": [{"content": {"parts": [{"functionCall": {"name": "book_appointment", "args": {"date": "2026-08-21"}}}]}}],
                "usageMetadata": {},
            })
        )
        result = await GeminiAdapter(api_key="k").complete_turn(_req())
    assert result.reply_text is None
    assert result.tool_calls[0].name == "book_appointment"
    assert json.loads(result.tool_calls[0].arguments) == {"date": "2026-08-21"}


@pytest.mark.asyncio
async def test_openai_tool_call_and_usage():
    with respx.mock as mock:
        mock.post("https://api.openai.com/v1/chat/completions").mock(
            return_value=httpx.Response(200, json={
                "choices": [{"message": {"content": None, "tool_calls": [{"function": {"name": "book_appointment", "arguments": "{}"}}]}}],
                "usage": {"prompt_tokens": 5, "completion_tokens": 2},
            })
        )
        result = await OpenAIAdapter(api_key="k").complete_turn(_req())
    assert result.tool_calls[0].name == "book_appointment"
    assert result.usage is not None and result.usage.output_tokens == 2


@pytest.mark.asyncio
async def test_gemini_history_translated_to_parts():
    captured: dict = {}
    req = LLMTurnRequest(
        system_policy="p",
        caller_turn="book me tomorrow",
        history=[
            {"role": "user", "content": "hello"},
            {"role": "assistant", "content": "hi, how can I help?"},
        ],
    )
    with respx.mock as mock:
        route = mock.post(
            "https://generativelanguage.googleapis.com/v1beta/models/gemini-3.6-flash:generateContent"
        ).mock(return_value=httpx.Response(200, json={"candidates": [{"content": {"parts": [{"text": "ok"}]}}]}))
        await GeminiAdapter(api_key="k").complete_turn(req)
        captured = json.loads(route.calls[0].request.content)
    assert captured["contents"] == [
        {"role": "user", "parts": [{"text": "hello"}]},
        {"role": "model", "parts": [{"text": "hi, how can I help?"}]},
        {"role": "user", "parts": [{"text": "book me tomorrow"}]},
    ]


@pytest.mark.asyncio
async def test_gemini_tool_result_uses_user_role():
    captured: dict = {}
    req = LLMTurnRequest(
        system_policy="p",
        caller_turn="thanks",
        history=[
            {"role": "user", "content": "book me tomorrow"},
            {"role": "assistant", "content": "",
             "tool_calls": [{"id": "call_1", "name": "check_availability", "arguments": "{}"}]},
            {"role": "tool", "tool_call_id": "call_1", "name": "check_availability",
             "content": json.dumps({"offers": []})},
        ],
    )
    with respx.mock as mock:
        route = mock.post(
            "https://generativelanguage.googleapis.com/v1beta/models/gemini-3.6-flash:generateContent"
        ).mock(return_value=httpx.Response(200, json={"candidates": [{"content": {"parts": [{"text": "ok"}]}}]}))
        await GeminiAdapter(api_key="k").complete_turn(req)
        captured = json.loads(route.calls[0].request.content)

    assert captured["contents"][1] == {
        "role": "model",
        "parts": [{"functionCall": {"name": "check_availability", "args": {}, "id": "call_1"}}],
    }
    # Gemini 3.x rejects the legacy "function" role — tool results must be a "user" turn.
    assert captured["contents"][2]["role"] == "user"
    fr = captured["contents"][2]["parts"][0]["functionResponse"]
    assert fr["name"] == "check_availability"
    assert fr["id"] == "call_1"


@pytest.mark.asyncio
async def test_gemini_error_mapping():
    with respx.mock as mock:
        mock.post("https://generativelanguage.googleapis.com/v1beta/models/gemini-3.6-flash:generateContent").mock(
            return_value=httpx.Response(429, json={})
        )
        with pytest.raises(RateLimitedError):
            await GeminiAdapter(api_key="k").complete_turn(_req())


@pytest.mark.asyncio
async def test_openai_unauthorized_is_permanent():
    with respx.mock as mock:
        mock.post("https://api.openai.com/v1/chat/completions").mock(
            return_value=httpx.Response(401, json={})
        )
        with pytest.raises(UnauthorizedError):
            await OpenAIAdapter(api_key="k").complete_turn(_req())


@pytest.mark.asyncio
async def test_openai_unavailable_is_retryable():
    with respx.mock as mock:
        mock.post("https://api.openai.com/v1/chat/completions").mock(
            return_value=httpx.Response(503, json={})
        )
        with pytest.raises(ProviderUnavailableError):
            await OpenAIAdapter(api_key="k").complete_turn(_req())
