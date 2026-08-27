"""Routing handler/observer: dispatch an ``EffectIntent`` to the adapter for its provider."""

from __future__ import annotations

from spine.domain.effects import (
    EffectIntent,
    EffectResult,
    NonRetryableEffectError,
    ReconciliationOutcome,
    ReconciliationVerdict,
)
from spine.ports.effects import EffectObserver, SideEffectHandler


class RoutingEffectHandler:
    def __init__(self, handlers: dict[str, SideEffectHandler]) -> None:
        self._handlers = handlers

    async def handle(self, intent: EffectIntent) -> EffectResult:
        handler = self._handlers.get(intent.provider)
        if handler is None:
            raise NonRetryableEffectError(f"no handler for provider {intent.provider!r}")
        return await handler.handle(intent)


class RoutingEffectObserver:
    def __init__(self, observers: dict[str, EffectObserver]) -> None:
        self._observers = observers

    async def read_observed(self, intent: EffectIntent, provider_reference: str | None = None) -> ReconciliationOutcome:
        observer = self._observers.get(intent.provider)
        if observer is None:
            return ReconciliationOutcome(
                ReconciliationVerdict.UNKNOWN,
                detail={"reason": f"no observer for provider {intent.provider!r}"},
            )
        return await observer.read_observed(intent, provider_reference)
