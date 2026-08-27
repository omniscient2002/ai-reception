"""Ports for inbound webhook ingestion.

``verify`` proves authenticity and resolves the (tenant, account) origin from the trusted
integration/credential boundary; ``normalize`` parses a verified payload into a canonical
``ExternalEvent``. Provider-specific parsing and semantics live behind these ports.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Protocol

from spine.domain.webhooks import ExternalEvent, VerifiedWebhook


class WebhookVerifier(Protocol):
    async def verify(self, headers: Mapping[str, str], raw_body: bytes) -> VerifiedWebhook:
        """Prove origin + identity; raise ``WebhookRejected`` if not authentic."""


class WebhookNormalizer(Protocol):
    def normalize(self, verified: VerifiedWebhook) -> ExternalEvent:
        """Parse a verified webhook into a canonical external event."""
