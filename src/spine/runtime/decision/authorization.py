"""Authorization: derive an ``ActorContext`` from a server-verified identity.

This is the ONLY sanctioned constructor of ``ActorContext``. Callers supply an
``AuthenticatedIdentity`` (identity only); permissions and trust come from server-side
sources (RBAC + trust evidence) wired at composition time — never from caller input.

The ``permission_lookup`` / ``trust_lookup`` callables must be backed by authoritative
state (an RBAC table, a trust ledger), not by the request path.
"""

from __future__ import annotations

from collections.abc import Callable

from spine.runtime.decision.context import ActorContext, AuthenticatedIdentity, TrustLevel

PermissionLookup = Callable[[AuthenticatedIdentity], frozenset[str]]
TrustLookup = Callable[[AuthenticatedIdentity], TrustLevel]


class AuthorizationService:
    def __init__(self, permission_lookup: PermissionLookup, trust_lookup: TrustLookup) -> None:
        self._permissions = permission_lookup
        self._trust = trust_lookup

    def resolve(self, identity: AuthenticatedIdentity) -> ActorContext:
        """Derive the ActorContext server-side. Never trusts caller-supplied permissions."""
        return ActorContext(
            tenant_id=identity.tenant_id,
            actor_id=identity.actor_id,
            permissions=self._permissions(identity),
            trust=self._trust(identity),
        )
