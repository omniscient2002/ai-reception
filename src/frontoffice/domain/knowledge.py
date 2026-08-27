"""Tenant-scoped business knowledge (pure domain)."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from uuid import UUID


class KnowledgeKind(str, Enum):
    BUSINESS_INFO = "business_info"
    SERVICE = "service"
    HOURS = "hours"
    FAQ = "faq"
    POLICY = "policy"
    PRICING = "pricing"
    LOCATION = "location"
    CONTACT = "contact"


@dataclass(frozen=True)
class KnowledgeItem:
    """One tenant-scoped knowledge entry. Keyed by (kind, key); value is authoritative text."""

    tenant_id: UUID
    kind: KnowledgeKind
    key: str
    value: str
