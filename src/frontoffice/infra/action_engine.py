"""The strict business-action boundary.

The AI layer only produces an ``ActionRequest``; this engine validates its arguments against
the action's declared schema, checks authorization (permissions) and tenant scope, runs
business-policy validation, derives a deterministic idempotency key, and delegates to the
authoritative handler (the spine). The result is a typed ``ActionResult`` — the AI layer is fed
this and nothing else, so it can never claim success the authoritative system did not produce.

An unclassified handler exception maps to ``UNKNOWN`` (may have happened → reconcile, never
claim), and engine rejections (unknown/unauthorized/invalid) map to ``FAILED`` (definitive).
"""

from __future__ import annotations

from frontoffice.domain.action import (
    ActionRequest,
    ActionResult,
    ActionStatus,
    derive_action_idempotency_key,
)
from frontoffice.infra.tool_executor import validate_arguments
from frontoffice.ports import ActionHandler, ActionRegistry, PolicyValidator


class ActionEngine:
    def __init__(
        self,
        registry: ActionRegistry,
        handlers: dict[str, ActionHandler],
        policies: dict[str, PolicyValidator] | None = None,
    ) -> None:
        self._registry = registry
        self._handlers = handlers
        self._policies = policies or {}

    async def execute(self, request: ActionRequest, *, permissions: frozenset[str]) -> ActionResult:
        spec = self._registry.get(request.name)
        if spec is None:
            return ActionResult(request.name, ActionStatus.FAILED, error="unknown action")

        if not spec.permissions <= permissions:
            return ActionResult(request.name, ActionStatus.FAILED, error="unauthorized action")

        _validated, error = validate_arguments(spec.input_schema, request.arguments)
        if error is not None:
            return ActionResult(request.name, ActionStatus.FAILED, error=error)

        if spec.policy is not None:
            validator = self._policies.get(spec.policy)
            if validator is not None:
                reason = await validator(request)
                if reason is not None:
                    return ActionResult(request.name, ActionStatus.ESCALATED, error=reason)

        key = (
            derive_action_idempotency_key(request.tenant_id, request.name, request.arguments)
            if spec.idempotent else None
        )

        handler = self._handlers.get(request.name)
        if handler is None:
            return ActionResult(request.name, ActionStatus.FAILED, idempotency_key=key,
                                error="no handler registered")

        try:
            result = await handler(request)
            if not isinstance(result, ActionResult):
                return ActionResult(request.name, ActionStatus.UNKNOWN, idempotency_key=key,
                                    error="handler returned a malformed result")
        except Exception as exc:  # unclassified → fail-safe toward UNKNOWN, never success
            return ActionResult(request.name, ActionStatus.UNKNOWN, idempotency_key=key,
                                error=f"unclassified: {exc}")

        if result.idempotency_key is None:
            return ActionResult(result.name, result.status, idempotency_key=key,
                                payload=result.payload, error=result.error)
        return result
