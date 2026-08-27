"""Ports for side-effect execution and observation."""

from __future__ import annotations

from typing import Protocol

from spine.domain.effects import EffectIntent, EffectResult, ReconciliationOutcome


class SideEffectHandler(Protocol):
    """Performs one external effect for an ``EffectIntent``.

    Raises a classified ``EffectError`` (retryable / non-retryable / ambiguous) when the
    effect cannot be completed. An unclassified exception is treated as ambiguous by the
    dispatcher (fail-safe toward UNKNOWN).
    """

    async def handle(self, intent: EffectIntent) -> EffectResult:
        ...


class EffectObserver(Protocol):
    """Reads the provider's *actual* state for an effect (used by reconciliation).

    Returns a ``ReconciliationOutcome`` — not an ``EffectResult`` — because reconciliation
    must distinguish *match* from *exists-but-mismatched* and *missing*, not merely report a
    status. ``provider_reference`` is the server-derived reference (e.g. a MessageId) captured
    from a prior accepted/succeeded attempt, when the provider's lookup is keyed on it.
    """

    async def read_observed(self, intent: EffectIntent, provider_reference: str | None = None) -> ReconciliationOutcome:
        ...
