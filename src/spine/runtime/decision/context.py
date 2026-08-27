"""Who is acting, and how much we may act for them.

An ``AuthenticatedIdentity`` is what the API boundary produces from *verified* claims
(JWT / phone-number mapping). An ``ActorContext`` (identity + permissions + trust) is
**derived** from it by ``AuthorizationService`` — it is never accepted as caller input.

The separation is the whole point: a caller can only supply *identity*, never
*authorization*. Permissions and trust come from server-side sources (RBAC + trust
evidence), not from anything the caller controls.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from uuid import UUID


class TrustLevel(str, Enum):
    UNKNOWN = "UNKNOWN"
    IDENTIFIED = "IDENTIFIED"
    VERIFIED = "VERIFIED"
    HIGH_RISK = "HIGH_RISK"
    HUMAN_ONLY = "HUMAN_ONLY"


@dataclass(frozen=True)
class AuthenticatedIdentity:
    """Server-verified identity (from JWT claims / phone-number mapping).

    Carries identity only — no permissions, no trust. It is NOT a capability grant.
    """

    tenant_id: UUID
    actor_id: UUID
    actor_kind: str  # "ai_employee" | "human" | "system"


@dataclass(frozen=True)
class ActorContext:
    """Derived authorization context. Produced ONLY by ``AuthorizationService.resolve``."""

    tenant_id: UUID
    actor_id: UUID
    permissions: frozenset[str]
    trust: TrustLevel
