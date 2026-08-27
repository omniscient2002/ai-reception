"""Scoped conversation memory (pure domain).

Structured facts, each tagged with its provenance. A model assumption is never mistaken for
a verified fact; tool results and business facts carry higher authority than caller claims.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from enum import Enum
from typing import Any


class FactSource(str, Enum):
    USER_PROVIDED = "USER_PROVIDED"          # the caller said it (unverified)
    VERIFIED_BUSINESS = "VERIFIED_BUSINESS"  # from tenant-scoped knowledge
    TOOL_RESULT = "TOOL_RESULT"              # an authoritative tool/system result
    MODEL_ASSUMPTION = "MODEL_ASSUMPTION"    # the model inferred it (never authoritative)


@dataclass(frozen=True)
class Fact:
    key: str
    value: Any
    source: FactSource

    @property
    def is_verified(self) -> bool:
        return self.source in (FactSource.VERIFIED_BUSINESS, FactSource.TOOL_RESULT)


@dataclass(frozen=True)
class ConversationMemory:
    """Immutable fact store for one conversation; ``remember`` returns a new instance."""

    facts: dict[str, Fact] = field(default_factory=dict)

    def remember(self, key: str, value: Any, source: FactSource) -> ConversationMemory:
        return replace(self, facts={**self.facts, key: Fact(key, value, source)})

    def get(self, key: str) -> Fact | None:
        return self.facts.get(key)

    def verified_facts(self) -> dict[str, Any]:
        return {k: f.value for k, f in self.facts.items() if f.is_verified}
