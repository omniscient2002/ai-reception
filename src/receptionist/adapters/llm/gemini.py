"""Gemini LLM adapter (doc §19). Translates canonical -> Gemini generateContent.

Canonical tools are a neutral list of {name, description, parameters(JSONSchema)}
dicts; the adapter maps them to Gemini functionDeclarations and maps functionCall
responses back to canonical LLMToolCall.
"""
import json
import time
from collections.abc import AsyncIterator
from typing import Any

import httpx

from receptionist.ports.canonical import (
    InvalidResponseError,
    LLMStreamEvent,
    LLMToolCall,
    LLMTurnRequest,
    LLMTurnResult,
    LLMUsage,
    ProviderTimeoutError,
    ProviderUnavailableError,
    RateLimitedError,
    TransportCapabilities,
    UnauthorizedError,
)
from receptionist.ports.llm import materialize_stream

_BASE = "https://generativelanguage.googleapis.com/v1beta"

_GEMINI_ROLES = {"user": "user", "assistant": "model", "model": "model"}


def _to_gemini_content(entry: dict[str, Any]) -> dict[str, object]:
    """Translate a canonical history entry to a Gemini content object.

    Text entries become {role, parts:[{text}]} (assistant -> model); tool
    results become a ``user`` turn with a ``functionResponse`` part; assistant
    tool calls become ``model`` with ``functionCall`` parts."""
    role = entry.get("role", "user")
    if role == "tool":
        response: object = {}
        try:
            response = json.loads(entry.get("content", "") or "{}")
        except (ValueError, TypeError):
            response = {"result": entry.get("content", "")}
        fr: dict[str, object] = {"name": entry.get("name", ""), "response": response}
        call_id = entry.get("tool_call_id")
        if call_id:
            fr["id"] = call_id
        # Gemini 3.x rejects the legacy "function" role; tool results must ride a
        # "user" turn or generateContent returns 400.
        return {"role": "user", "parts": [{"functionResponse": fr}]}
    if "tool_calls" in entry:
        parts: list[dict[str, object]] = []
        for tc in entry["tool_calls"]:
            args: object = {}
            try:
                args = json.loads(tc.get("arguments") or "{}")
            except (ValueError, TypeError):
                args = {}
            fc: dict[str, object] = {"name": tc.get("name", ""), "args": args}
            call_id = tc.get("id")
            if call_id:
                fc["id"] = call_id
            parts.append({"functionCall": fc})
        return {"role": "model", "parts": parts}
    mapped = _GEMINI_ROLES.get(role, "user")
    return {"role": mapped, "parts": [{"text": entry.get("content", "")}]}


def _map_error(status: int, body: str) -> Exception:
    if status in (401, 403):
        return UnauthorizedError(f"gemini unauthorized: {status}")
    if status == 429:
        return RateLimitedError("gemini rate limited")
    if status >= 500:
        return ProviderUnavailableError(f"gemini unavailable: {status}")
    return InvalidResponseError(f"gemini error {status}: {body[:200]}")


class GeminiAdapter:
    def __init__(self, *, api_key: str, model: str = "gemini-3.6-flash",
                 timeout_seconds: float = 15.0) -> None:
        self._api_key = api_key
        self._model = model
        self._timeout = timeout_seconds

    async def complete_turn(self, req: LLMTurnRequest) -> LLMTurnResult:
        contents: list[dict[str, object]] = [
            _to_gemini_content(h) for h in req.history
        ]
        if req.caller_turn:
            contents.append({"role": "user", "parts": [{"text": req.caller_turn}]})

        body: dict[str, object] = {
            "system_instruction": {"parts": [{"text": req.system_policy}]},
            "contents": contents,
            "generationConfig": {"temperature": 0.2},
        }
        if req.tools:
            body["tools"] = [{"functionDeclarations": req.tools}]

        url = f"{_BASE}/models/{self._model}:generateContent"
        started = time.perf_counter()
        try:
            async with httpx.AsyncClient(timeout=self._timeout) as client:
                response = await client.post(url, json=body, headers={"x-goog-api-key": self._api_key})
        except httpx.TimeoutException as exc:
            raise ProviderTimeoutError("gemini timed out") from exc
        except httpx.RequestError as exc:
            raise ProviderUnavailableError(f"gemini network error: {exc}") from exc

        latency_ms = int((time.perf_counter() - started) * 1000)
        if response.status_code != 200:
            raise _map_error(response.status_code, response.text)

        data = response.json()
        candidate = (data.get("candidates") or [{}])[0]
        parts = (candidate.get("content") or {}).get("parts", [])

        reply_parts: list[str] = []
        tool_calls: list[LLMToolCall] = []
        for part in parts:
            if "text" in part:
                reply_parts.append(str(part["text"]))
            if "functionCall" in part:
                fc = part["functionCall"]
                tool_calls.append(LLMToolCall(
                    name=str(fc.get("name", "")),
                    arguments=json.dumps(fc.get("args", {}) or {}),
                ))

        metadata = data.get("usageMetadata") or {}
        usage = LLMUsage(
            input_tokens=int(metadata.get("promptTokenCount") or 0),
            output_tokens=int(metadata.get("candidatesTokenCount") or 0),
            latency_ms=latency_ms,
        )
        return LLMTurnResult(
            reply_text="\n".join(reply_parts) if reply_parts else None,
            tool_calls=tool_calls, usage=usage,
        )

    def stream_turn(self, req: LLMTurnRequest) -> AsyncIterator[LLMStreamEvent]:
        # Native streaming UNVERIFIED — batch fallback until a native stream is proven.
        return materialize_stream(self.complete_turn, req)

    @property
    def capabilities(self) -> TransportCapabilities:
        return TransportCapabilities(streaming_llm=False)
