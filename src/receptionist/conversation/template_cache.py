"""Per-tenant response template cache (Phase 12).

Templates answer deterministic intents (greeting, FAQ, hours) with zero LLM cost on the hot
path. Entries are versioned so a stale tenant config misses instead of serving old copy.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class CachedTemplate:
    text: str
    version: int


class ResponseTemplateCache:
    """In-memory, per-tenant, versioned template cache (keyed on ``(tenant_id, key)``)."""

    def __init__(self) -> None:
        self._entries: dict[tuple[str, str], CachedTemplate] = {}

    def put(self, *, tenant_id: str, key: str, version: int, text: str) -> None:
        self._entries[(tenant_id, key)] = CachedTemplate(text=text, version=version)

    def get(self, *, tenant_id: str, key: str) -> CachedTemplate | None:
        return self._entries.get((tenant_id, key))

    def get_text(self, *, tenant_id: str, key: str, min_version: int = 0) -> str | None:
        """Return template text if present and at least ``min_version`` (else ``None``)."""
        entry = self._entries.get((tenant_id, key))
        if entry is None or entry.version < min_version:
            return None
        return entry.text

    def invalidate(self, *, tenant_id: str, key: str) -> None:
        self._entries.pop((tenant_id, key), None)
