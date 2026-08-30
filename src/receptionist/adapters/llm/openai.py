"""OpenAI-compatible LLM adapter (doc §19): batch + native SSE streaming.

Works against any OpenAI-compatible endpoint (OpenAI, aihubmix, Groq, vLLM, …) by setting
``base_url``. ``complete_turn`` is the batch contract; ``stream_turn`` is a real Server-Sent
Events stream (``stream=true``) that yields content deltas as they arrive and a terminal event
carrying any accumulated tool calls. ``TransportCapabilities(streaming_llm=True)``.
"""
import json
import time
from collections.abc import AsyncIterator

import httpx
import structlog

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

_BASE = "https://api.openai.com/v1"

logger = structlog.get_logger(__name__)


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
                 base_url: str = _BASE, timeout_seconds: float = 15.0,
                 max_tokens: int = 512) -> None:
        self._api_key = api_key
        self._model = model
        self._base_url = base_url.rstrip("/")
        self._timeout = timeout_seconds
        self._max_tokens = max_tokens

    def _messages(self, req: LLMTurnRequest) -> list[dict[str, object]]:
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
        return messages

    def _body(self, req: LLMTurnRequest, *, stream: bool) -> dict[str, object]:
        body: dict[str, object] = {
            "model": self._model,
            "messages": self._messages(req),
            "temperature": 0.2,
            "stream": stream,
            # Reasoning models (deepseek-v4-flash etc.) burn tokens on
            # ``reasoning_content`` before emitting ``content``; without a bound the
            # provider default can be too small and truncate to an empty reply.
            "max_tokens": self._max_tokens,
        }
        if req.tools:
            body["tools"] = [
                {"type": "function", "function": t} for t in req.tools
            ]
        return body

    async def complete_turn(self, req: LLMTurnRequest) -> LLMTurnResult:
        body = self._body(req, stream=False)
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

        content = message.get("content")
        finish = choice.get("finish_reason")
        if not content and message.get("reasoning_content"):
            # The model spent its budget on reasoning and produced no text (and no
            # tool call) — surface it so the caller can degrade instead of going silent.
            logger.warning(
                "openai_empty_reasoning", model=self._model, finish_reason=finish,
                reasoning_len=len(str(message.get("reasoning_content"))),
            )

        usage_data = data.get("usage") or {}
        usage = LLMUsage(
            input_tokens=int(usage_data.get("prompt_tokens") or 0),
            output_tokens=int(usage_data.get("completion_tokens") or 0),
            latency_ms=latency_ms,
        )
        return LLMTurnResult(
            reply_text=content,
            tool_calls=tool_calls, usage=usage,
        )

    async def stream_turn(self, req: LLMTurnRequest) -> AsyncIterator[LLMStreamEvent]:
        """Native SSE stream: yield content deltas, then a terminal event with tool calls."""
        body = self._body(req, stream=True)
        url = f"{self._base_url}/chat/completions"
        started = time.perf_counter()
        tool_fragments: dict[int, dict[str, str]] = {}
        try:
            async with httpx.AsyncClient(timeout=self._timeout) as client:
                async with client.stream(
                    "POST", url, json=body,
                    headers={"Authorization": f"Bearer {self._api_key}"},
                ) as response:
                    if response.status_code != 200:
                        body_text = (await response.aread()).decode("utf-8", "replace")
                        raise _map_error(response.status_code, body_text)
                    async for line in response.aiter_lines():
                        if not line.startswith("data:"):
                            continue
                        data = line[5:].strip()
                        if data == "[DONE]":
                            break
                        try:
                            chunk = json.loads(data)
                        except ValueError:
                            continue
                        choice = (chunk.get("choices") or [{}])[0]
                        delta = choice.get("delta") or {}
                        if delta.get("content"):
                            yield LLMStreamEvent(delta=delta["content"])
                        for tc in delta.get("tool_calls") or []:
                            idx = int(tc.get("index", 0))
                            frag = tool_fragments.setdefault(idx, {"id": "", "name": "", "arguments": ""})
                            if tc.get("id"):
                                frag["id"] = str(tc["id"])
                            fn = tc.get("function") or {}
                            if fn.get("name"):
                                frag["name"] = str(fn["name"])
                            if fn.get("arguments"):
                                frag["arguments"] += str(fn["arguments"])
        except httpx.TimeoutException as exc:
            raise ProviderTimeoutError("openai timed out") from exc
        except httpx.RequestError as exc:
            raise ProviderUnavailableError(f"openai network error: {exc}") from exc

        tool_calls = [
            LLMToolCall(name=f["name"], arguments=f["arguments"], id=f["id"])
            for f in tool_fragments.values()
        ]
        yield LLMStreamEvent(
            tool_calls=tool_calls,
            usage=LLMUsage(
                input_tokens=0, output_tokens=0,
                latency_ms=int((time.perf_counter() - started) * 1000),
            ),
            finished=True,
        )

    @property
    def capabilities(self) -> TransportCapabilities:
        return TransportCapabilities(streaming_llm=True)
