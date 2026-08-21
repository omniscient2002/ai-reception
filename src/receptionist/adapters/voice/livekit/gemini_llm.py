"""LiveKit LLM plugin wrapping our Gemini adapter (doc §19).

Extracts the system prompt + caller turn from the LiveKit chat context, calls
the provider, and maps reply text + tool calls back to LiveKit ChatChunks.
"""
import json
import uuid
from collections.abc import AsyncGenerator
from typing import Any

from livekit.agents import APIConnectOptions, llm

from receptionist.ports.canonical import LLMTurnRequest
from receptionist.ports.llm import LLMProvider


def _content_str(content: Any) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return " ".join(
            part.get("text", "") if isinstance(part, dict) else str(part)
            for part in content
        )
    return str(content or "")


class GeminiLLM(llm.LLM):
    def __init__(self, *, provider: LLMProvider,
                 tools: list[dict[str, Any]] | None = None) -> None:
        super().__init__()
        self._provider = provider
        self._tools = tools or []

    def chat(self, *, chat_ctx: llm.ChatContext, tools: list[llm.Tool] | None = None,
             conn_options: APIConnectOptions = APIConnectOptions(),
             **kwargs: Any) -> llm.LLMStream:  # type: ignore[override]
        return _GeminiStream(self, chat_ctx=chat_ctx, tools=tools, conn_options=conn_options)


class _GeminiStream(llm.LLMStream):
    async def _run(self) -> AsyncGenerator[llm.ChatChunk, None]:  # type: ignore[override]
        parent: GeminiLLM = self._llm  # type: ignore[attr-defined]
        messages = self._chat_ctx.messages()  # type: ignore[attr-defined]

        system_parts: list[str] = []
        caller_turn = ""
        for m in messages:
            role = str(m.role)
            if role == "system":
                system_parts.append(_content_str(m.content))
            elif role == "user":
                caller_turn = _content_str(m.content)
        system_policy = "\n".join(system_parts)
        if not caller_turn:
            caller_turn = "hello"

        result = await parent._provider.complete_turn(LLMTurnRequest(
            system_policy=system_policy,
            caller_turn=caller_turn,
            tools=parent._tools,
        ))

        tool_calls: list[llm.FunctionToolCall] = []
        for tc in result.tool_calls:
            try:
                args: Any = json.loads(tc.arguments) if tc.arguments else {}
            except (ValueError, TypeError):
                args = {}
            tool_calls.append(llm.FunctionToolCall(
                type="function", name=tc.name, arguments=args,
                call_id=f"call_{uuid.uuid4().hex[:12]}",
            ))

        yield llm.ChatChunk(
            id=f"chunk_{uuid.uuid4().hex[:12]}",
            delta=llm.ChoiceDelta(
                role="assistant",
                content=result.reply_text or "",
                tool_calls=tool_calls,
            ),
        )
