"""OpenAI-compatible LLM adapter (doc §19). Primary fallback and the base for
any OpenAI-compatible self-hosted endpoint (vLLM later)."""
import time
from collections.abc import AsyncIterator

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

_BASE = "https://api.openai.com/v1"


def _map_error(status: int, body: str) -> Exception:
    if status in (401, 403):
        return UnauthorizedError(f"openai unauthorized: {status}")
    if status == 429:
        return RateLimitedError("openai rate limited")
    if status >= 500:
        return ProviderUnavailableError(f"openai unavailable: {status}")
    return InvalidResponseError(f"openai error {status}: {body[:200]}")


class OpenAIAdapter:
    def __init__(self, *, api_key: str, model: str = "gpt-4.1-mini",
                 base_url: str = _BASE, timeout_seconds: float = 15.0) -> None:
        self._api_key = api_key
        self._model = model
        self._base_url = base_url.rstrip("/")
        self._timeout = timeout_seconds

    async def complete_turn(self, req: LLMTurnRequest) -> LLMTurnResult:
        messages: list[dict[str, object]] = [{"role": "system", "content": req.system_policy}]
        for h in req.history:
            role = h.get("role", "user")
            if role == "tool":
                messages.append({
                    "role": "tool",
                    "tool_call_id": h.get("tool_call_id", ""),
                    "content": h.get("content", ""),
                })
            elif "tool_calls" in h:
                serialized_calls = [
                    {
                        "id": tc.get("id", ""),
                        "type": "function",
                        "function": {"name": tc.get("name", ""), "arguments": tc.get("arguments", "{}")},
                    }
                    for tc in h["tool_calls"]
                ]
                messages.append({"role": "assistant", "content": h.get("content"), "tool_calls": serialized_calls})
            else:
                messages.append({"role": role, "content": h.get("content", "")})
        if req.caller_turn:
            messages.append({"role": "user", "content": req.caller_turn})

        body: dict[str, object] = {
            "model": self._model,
            "messages": messages,
            "temperature": 0.2,
        }
        if req.tools:
            body["tools"] = [
                {"type": "function", "function": t} for t in req.tools
            ]

        url = f"{self._base_url}/chat/completions"
        started = time.perf_counter()
        try:
            async with httpx.AsyncClient(timeout=self._timeout) as client:
                response = await client.post(
                    url, json=body,
                    headers={"Authorization": f"Bearer {self._api_key}"},
                )
        except httpx.TimeoutException as exc:
            raise ProviderTimeoutError("openai timed out") from exc
        except httpx.RequestError as exc:
            raise ProviderUnavailableError(f"openai network error: {exc}") from exc

        latency_ms = int((time.perf_counter() - started) * 1000)
        if response.status_code != 200:
            raise _map_error(response.status_code, response.text)

        data = response.json()
        choice = (data.get("choices") or [{}])[0]
        message = choice.get("message") or {}

        tool_calls: list[LLMToolCall] = []
        for tc in message.get("tool_calls") or []:
            fn = tc.get("function") or {}
            tool_calls.append(LLMToolCall(
                name=str(fn.get("name", "")),
                arguments=str(fn.get("arguments") or "{}"),
                id=str(tc.get("id") or ""),
            ))

        usage_data = data.get("usage") or {}
        usage = LLMUsage(
            input_tokens=int(usage_data.get("prompt_tokens") or 0),
            output_tokens=int(usage_data.get("completion_tokens") or 0),
            latency_ms=latency_ms,
        )
        return LLMTurnResult(
            reply_text=message.get("content"),
            tool_calls=tool_calls, usage=usage,
        )

    def stream_turn(self, req: LLMTurnRequest) -> AsyncIterator[LLMStreamEvent]:
        # Native SSE streaming UNVERIFIED — batch fallback until a native stream is proven.
        return materialize_stream(self.complete_turn, req)

    @property
    def capabilities(self) -> TransportCapabilities:
        return TransportCapabilities(streaming_llm=False)
