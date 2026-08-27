"""Shared fakes for effect-dispatch/reconciliation tests.

The fake provider persists its *ground truth* (what actually landed, with the payload
fingerprint it actually applied), so reconciliation drills can assert that an ambiguous
outcome is resolved against the provider's real state — and that a mismatch is detected as
DRIFT rather than success.
"""

from __future__ import annotations

from spine.domain.effects import (
    AmbiguousEffectError,
    EffectIntent,
    EffectResult,
    EffectStatus,
    NonRetryableEffectError,
    ReconciliationOutcome,
    ReconciliationVerdict,
    RetryableEffectError,
)


class FakeEffectProvider:
    def __init__(self) -> None:
        self.applied: dict[str, str] = {}   # effect_key → payload fingerprint actually applied
        self.attempt_log: list[str] = []    # effect_key of every handle() call
        self.behavior: dict[str, str] = {}  # effect_type → success|retryable|nonretryable|ambiguous|…
        self.failed: set[str] = set()       # definitively-failed effect keys
        self.uncertain: set[str] = set()    # keys the provider cannot resolve

    async def handle(self, intent: EffectIntent) -> EffectResult:
        self.attempt_log.append(intent.effect_id.key)
        behavior = self.behavior.get(intent.effect_type, "success")
        if behavior in ("retryable", "timeout_before_send"):
            raise RetryableEffectError("connection refused before any bytes sent")
        if behavior == "nonretryable":
            self.failed.add(intent.effect_id.key)
            raise NonRetryableEffectError("invalid request")
        if behavior in ("ambiguous", "timeout_after_send", "malformed"):
            # the provider actually applied the effect, but the response was lost/garbled
            self.applied[intent.effect_id.key] = intent.payload_fingerprint
            raise AmbiguousEffectError("timeout after send")
        # success (and "drift" applies a mismatched fingerprint to simulate provider drift)
        self.applied[intent.effect_id.key] = "WRONG" if behavior == "drift" else intent.payload_fingerprint
        return EffectResult(intent.effect_id, EffectStatus.SUCCEEDED, provider_reference=f"ref:{intent.effect_id.key}")

    async def read_observed(self, intent: EffectIntent, provider_reference: str | None = None) -> ReconciliationOutcome:
        key = intent.effect_id.key
        if key in self.applied:
            if self.applied[key] == intent.payload_fingerprint:
                return ReconciliationOutcome(ReconciliationVerdict.MATCH, provider_reference=f"ref:{key}")
            return ReconciliationOutcome(ReconciliationVerdict.DRIFT, provider_reference=f"ref:{key}")
        if key in self.failed:
            return ReconciliationOutcome(ReconciliationVerdict.FAILED)
        if key in self.uncertain:
            return ReconciliationOutcome(ReconciliationVerdict.UNKNOWN)
        return ReconciliationOutcome(ReconciliationVerdict.MISSING)

    def set_behavior(self, effect_type: str, behavior: str) -> None:
        self.behavior[effect_type] = behavior

    @property
    def applied_count(self) -> int:
        return len(self.applied)
