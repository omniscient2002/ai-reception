"""Generic webhook processor: verify → persist → dedupe → claim → normalize → correlate →
verify ownership → fenced transition → mark processed.

Two entry points mirror the designed inbox contract:

- ``accept`` — the request path: prove authenticity, durably persist the event, then ACK
  (fast). No effect is mutated here.
- ``process_due`` — the worker path: claim accepted events and resolve them against the
  effect state machine (idempotent, crash-safe).

Provider-specific parsing/semantics live in the ``WebhookVerifier``/``WebhookNormalizer``
implementations; this class only does generic ingestion, persistence, routing, and
state-transition enforcement.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from datetime import UTC, datetime

from spine.domain.webhooks import ExternalEvent, ExternalOutcome, VerifiedWebhook, WebhookRejected
from spine.infra.effects_repo import DONE, ESCALATED, FAILED, EffectStateRepository
from spine.infra.models import EffectStateRow, WebhookInboxRow
from spine.infra.webhook_repo import WebhookInboxRepository
from spine.ports.webhooks import WebhookNormalizer, WebhookVerifier


def _terminal(event: ExternalEvent, effect: EffectStateRow) -> str | None:
    """Map a normalized event to a terminal effect status (or None for no transition).

    A provider-verified fact that does not match the effect (amount/currency/effectKey) is
    DRIFT → escalated, never success. UNKNOWN/PENDING never transition.
    """
    if event.outcome in (ExternalOutcome.UNKNOWN, ExternalOutcome.PENDING):
        return None
    if event.outcome is ExternalOutcome.DRIFT or not _facts_match(event, effect):
        return ESCALATED
    if event.outcome is ExternalOutcome.SUCCEEDED:
        return DONE
    if event.outcome is ExternalOutcome.FAILED:
        return FAILED
    return None


def _facts_match(event: ExternalEvent, effect: EffectStateRow) -> bool:
    for key, expected in event.facts.items():
        if key == "effectKey":
            if expected != effect.effect_key:
                return False
            continue
        actual = effect.payload.get(key)
        # Currency codes (and other string facts) are case-insensitive; the effect payload
        # stores the caller's original casing while the provider reports the canonical casing.
        if isinstance(expected, str) and isinstance(actual, str):
            if expected.casefold() != actual.casefold():
                return False
        elif actual != expected:
            return False
    return True


def _reconstruct(row: WebhookInboxRow) -> VerifiedWebhook:
    return VerifiedWebhook(
        provider=row.provider,
        tenant_id=row.tenant_id,
        account_id=row.account_id,
        event_id=row.event_id,
        event_type=row.event_type,
        raw_body=bytes(row.raw_body),
    )


class WebhookProcessor:
    def __init__(
        self,
        inbox: WebhookInboxRepository,
        verifier: WebhookVerifier,
        normalizer: WebhookNormalizer,
        effects: EffectStateRepository,
        *,
        worker: str = "webhook-1",
        now: Callable[[], datetime] | None = None,
        lease_seconds: int = 30,
    ) -> None:
        self._inbox = inbox
        self._verifier = verifier
        self._normalizer = normalizer
        self._effects = effects
        self._worker = worker
        self._now = now or (lambda: datetime.now(UTC))
        self._lease_seconds = lease_seconds

    async def accept(self, headers: Mapping[str, str], raw_body: bytes) -> bool:
        """Verify + durably persist (ACK fast). Raises ``WebhookRejected`` on bad auth.

        Returns ``True`` if the event was newly accepted, ``False`` for a duplicate delivery.
        """
        verified = await self._verifier.verify(headers, raw_body)
        _row, inserted = await self._inbox.persist(verified)
        return inserted

    async def process_due(self, limit: int = 100) -> int:
        now = self._now()
        processed = 0
        for row in await self._inbox.poll_due(now, limit):
            claimed = await self._inbox.claim(row.id, self._worker, now, self._lease_seconds)
            if claimed is None:
                continue  # another worker owns it, or it is already processed
            await self._process_claimed(claimed)
            processed += 1
        return processed

    async def _process_claimed(self, row: WebhookInboxRow) -> None:
        now = self._now()
        verified = _reconstruct(row)
        try:
            event = self._normalizer.normalize(verified)
        except WebhookRejected as exc:
            await self._inbox.mark_failed(row.id, error=str(exc))
            return

        # No terminal outcome → nothing to settle (e.g. refund read-only, "sent", unknown).
        if event.outcome in (ExternalOutcome.UNKNOWN, ExternalOutcome.PENDING):
            await self._inbox.mark_processed(row.id, correlation=event.outcome.value, now=now)
            return

        effect = await self._effects.find_by_reference(
            row.tenant_id, row.provider, row.account_id, event.resource_id
        )
        if effect is None:
            # Authenticated, but no effect belongs to this resource → cannot settle, never fabricate.
            await self._inbox.mark_processed(row.id, correlation="UNMATCHED", now=now)
            return

        terminal = _terminal(event, effect)
        if terminal is not None:
            await self._effects.settle_external(effect.effect_key, to_status=terminal, now=now)
        await self._inbox.mark_processed(row.id, correlation=effect.effect_key, now=now)
