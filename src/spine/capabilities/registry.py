"""The capability registry: atomic capabilities as *data* (no functions here).

A capability is the unit of "what the platform can do" and the sole bridge between an
AI proposal and the domain. The registry is deliberately small (~tens of atomics, never
thousands); generic verbs over typed targets keep it bounded.

Preconditions are referenced by *name* here and bound to functions by the Decision Engine,
so this module stays free of runtime/decision imports (no circular dependency).
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum


class Risk(str, Enum):
    """Action risk tier (drives disposition)."""

    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"
    CRITICAL = "CRITICAL"


@dataclass(frozen=True)
class Capability:
    """A versioned, typed, declared operation."""

    id: str
    namespace: str
    version: int
    permissions: frozenset[str]
    risk: Risk
    preconditions: tuple[str, ...] = ()


class CapabilityResolver:
    """Resolve a capability id to its descriptor (or ``None`` if unknown)."""

    def __init__(self, capabilities: dict[str, Capability]) -> None:
        self._capabilities = capabilities

    def resolve(self, capability_id: str) -> Capability | None:
        try:
            return self._capabilities.get(capability_id)
        except TypeError:
            return None  # unhashable capability id (malformed input) → unknown


# The atomic registry (code-owned; a template only *configures* these, never adds new ones
# without a platform-level review).
REGISTRY: dict[str, Capability] = {
    "booking.create": Capability(
        id="booking.create", namespace="booking", version=1,
        permissions=frozenset({"booking.write"}), risk=Risk.MEDIUM,
        preconditions=("slot_free",),
    ),
    "booking.cancel": Capability(
        id="booking.cancel", namespace="booking", version=1,
        permissions=frozenset({"booking.write"}), risk=Risk.MEDIUM,
    ),
    "entity.create": Capability(
        id="entity.create", namespace="entity", version=1,
        permissions=frozenset({"entity.write"}), risk=Risk.LOW,
    ),
    "knowledge.answer": Capability(
        id="knowledge.answer", namespace="knowledge", version=1,
        permissions=frozenset({"knowledge.read"}), risk=Risk.LOW,
    ),
    "payment.refund": Capability(
        id="payment.refund", namespace="money", version=1,
        permissions=frozenset({"money.write"}), risk=Risk.HIGH,
    ),
}
