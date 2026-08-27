"""Credential resolution port.

Credentials are resolved by a trusted resolver, keyed on the ``ProviderAccountRef`` — never
from the effect payload, never from the provider response, never stored in domain objects or
``EffectResult``. The resolver is the authority for which tenant may use which provider account.
"""

from __future__ import annotations

from typing import Protocol

from spine.domain.effects import ProviderAccountRef


class CredentialResolver(Protocol):
    """Resolve the credential for a provider account, or ``None`` if unknown/revoked."""

    def resolve(self, account: ProviderAccountRef) -> str | None:
        ...
