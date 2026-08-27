"""Shared fakes for effect-dispatch/reconciliation tests.

The fake provider *persists* what it actually applied (ground truth), so reconciliation
drills can assert that an ambiguous outcome is resolved against the provider's real state —
and that nothing was duplicated.
"""

from __future__ import annotations

from spine.domain.effects import (
    AmbiguousEffectError,
    EffectIntent,
    EffectResult,
    EffectStatus,
    NonRetryableEffectError,
    RetryableEffectError,
)


class FakeEffectProvider:
    def __init__(self) -> None:
        self.applied: dict[str, EffectResult] = {}   # effect_key → what actually landed
        self.attempt_log: list[str] = []             # effect_key of every handle() call
        self.behavior: dict[str, str] = {}           # effect_type → success|retryable|nonretryable|ambiguous

    async def handle(self, intent: EffectIntent) -> EffectResult:
        self.attempt_log.append(intent.effect_id.key)
        behavior = self.behavior.get(intent.effect_type, "success")
        if behavior == "retryable":
            raise RetryableEffectError("connection refused")
        if behavior == "nonretryable":
            raise NonRetryableEffectError("invalid request")
        if behavior == "ambiguous":
            # The provider *actually* applied the effect, but the response was lost.
            result = EffectResult(intent.effect_id, EffectStatus.SUCCEEDED, provider_reference=f"ref:{intent.effect_id.key}")
            self.applied[intent.effect_id.key] = result
            raise AmbiguousEffectError("timeout after send")
        result = EffectResult(intent.effect_id, EffectStatus.SUCCEEDED, provider_reference=f"ref:{intent.effect_id.key}")
        self.applied[intent.effect_id.key] = result
        return result

    async def read_observed(self, intent: EffectIntent) -> EffectResult:
        return self.applied.get(intent.effect_id.key) or EffectResult(intent.effect_id, EffectStatus.UNKNOWN)

    def set_behavior(self, effect_type: str, behavior: str) -> None:
        self.behavior[effect_type] = behavior

    @property
    def applied_count(self) -> int:
        return len(self.applied)
