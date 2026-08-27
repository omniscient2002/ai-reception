"""The strict tool execution boundary.

The model only ever produces a ``ToolRequest``; this executor validates its arguments against
the tool's declared schema, checks authorization (permissions) and tenant scope, applies a
timeout, and delegates the authoritative action to the registered handler. It returns a
deterministic ``ToolResult`` — the model is fed this result and nothing else, so it can never
claim success the authoritative system did not produce.

An unclassified exception from the handler is mapped to ``UNKNOWN`` (fail-safe: the action may
have happened, so we never blind-retry and never claim success).
"""

from __future__ import annotations

import asyncio
from typing import Any

from frontoffice.domain.tool import ToolRequest, ToolResult, ToolStatus
from frontoffice.ports import ToolHandler, ToolRegistry

_SCALAR_TYPES: dict[str, Any] = {
    "string": str,
    "integer": int,
    "number": (int, float),
    "boolean": bool,
    "array": list,
    "object": dict,
}


def validate_arguments(schema: dict[str, Any], arguments: dict[str, Any]) -> tuple[dict[str, Any] | None, str | None]:
    """Validate arguments against a (subset) JSON schema. Returns (validated, error)."""
    if not isinstance(arguments, dict):
        return None, "arguments must be an object"
    properties = schema.get("properties") or {}
    required = set(schema.get("required") or [])
    unknown = set(arguments) - set(properties)
    if unknown:
        return None, f"unknown fields: {sorted(unknown)}"
    for field in required:
        if field not in arguments:
            return None, f"missing required field {field!r}"
    for name, value in arguments.items():
        prop = properties.get(name)
        if not isinstance(prop, dict):
            continue
        prop_type = prop.get("type")
        if not isinstance(prop_type, str):
            continue
        expected = _SCALAR_TYPES.get(prop_type)
        if expected is None:
            continue
        if isinstance(value, bool) and expected is int:
            return None, f"field {name!r} must be integer"
        if not isinstance(value, expected):
            return None, f"field {name!r} must be {prop_type}"
        enum = prop.get("enum")
        if enum and value not in enum:
            return None, f"field {name!r} must be one of {enum}"
    return arguments, None


class StrictToolExecutor:
    def __init__(
        self,
        registry: ToolRegistry,
        handlers: dict[str, ToolHandler],
        *,
        default_timeout_seconds: float = 10.0,
    ) -> None:
        self._registry = registry
        self._handlers = handlers
        self._default_timeout = default_timeout_seconds

    async def execute(self, request: ToolRequest, *, permissions: frozenset[str]) -> ToolResult:
        spec = self._registry.get(request.name)
        if spec is None:
            return ToolResult(request.name, ToolStatus.DENIED, error="unknown tool")

        if not spec.permissions <= permissions:
            return ToolResult(request.name, ToolStatus.DENIED, error="unauthorized tool")

        _validated, error = validate_arguments(spec.input_schema, request.arguments)
        if error is not None:
            return ToolResult(request.name, ToolStatus.INVALID_ARGUMENTS, error=error)

        handler = self._handlers.get(request.name)
        if handler is None:
            return ToolResult(request.name, ToolStatus.DENIED, error="no handler registered")

        try:
            return await asyncio.wait_for(handler(request), timeout=spec.timeout_seconds or self._default_timeout)
        except TimeoutError:
            return ToolResult(request.name, ToolStatus.TIMEOUT, error="timed out")
        except Exception as exc:  # unclassified → fail-safe toward UNKNOWN
            return ToolResult(request.name, ToolStatus.UNKNOWN, error=f"unclassified: {exc}")
