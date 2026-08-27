"""Declared tools (specs + handler factories) for the front-office engine.

Handlers are the authoritative system (or a thin adapter over it); the engine never calls
business logic directly. ``business.lookup`` is read-only and tenant-scoped; ``booking.request``
is state-changing and its handler returns the authoritative result (only a confirmed result
may carry a confirmation code).
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any

from frontoffice.domain.knowledge import KnowledgeKind
from frontoffice.domain.tool import ToolRequest, ToolResult, ToolSpec, ToolStatus
from frontoffice.ports import KnowledgeRepository, ToolHandler

KNOWLEDGE_LOOKUP = ToolSpec(
    name="business.lookup",
    input_schema={
        "type": "object",
        "properties": {
            "kind": {"type": "string", "enum": [k.value for k in KnowledgeKind]},
            "key": {"type": "string"},
        },
        "required": ["kind"],
    },
    permissions=frozenset({"knowledge.read"}),
    state_changing=False,
    timeout_seconds=5.0,
    handler="business.lookup",
)

BOOKING_REQUEST = ToolSpec(
    name="booking.request",
    input_schema={
        "type": "object",
        "properties": {
            "resource_id": {"type": "string"},
            "window_start": {"type": "string"},
            "window_end": {"type": "string"},
        },
        "required": ["resource_id", "window_start", "window_end"],
    },
    permissions=frozenset({"booking.write"}),
    state_changing=True,
    timeout_seconds=15.0,
    handler="booking.request",
)

REGISTRY: dict[str, ToolSpec] = {
    KNOWLEDGE_LOOKUP.name: KNOWLEDGE_LOOKUP,
    BOOKING_REQUEST.name: BOOKING_REQUEST,
}


class _Registry:
    def get(self, name: str) -> ToolSpec | None:
        return REGISTRY.get(name)


def knowledge_lookup_handler(knowledge: KnowledgeRepository) -> ToolHandler:
    async def handle(request: ToolRequest) -> ToolResult:
        kind = request.arguments["kind"]
        key = request.arguments.get("key")
        try:
            items = await knowledge.query(request.tenant_id, KnowledgeKind(kind), key)
        except ValueError:
            return ToolResult(request.name, ToolStatus.INVALID_ARGUMENTS, error="invalid knowledge kind")
        if not items:
            return ToolResult(request.name, ToolStatus.FAILED, error="no information available")
        return ToolResult(request.name, ToolStatus.SUCCEEDED, payload={
            "items": [{"kind": i.kind.value, "key": i.key, "value": i.value} for i in items],
        })

    return handle


def booking_request_handler(book: Callable[[dict[str, Any]], Awaitable[ToolResult]]) -> ToolHandler:
    """Wrap an authoritative booking action. The action returns its own ToolResult."""

    async def handle(request: ToolRequest) -> ToolResult:
        return await book(request.arguments)

    return handle
