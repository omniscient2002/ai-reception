"""A Proposal is the AI's structured output — a request, with no authority."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class Proposal:
    capability: str
    arguments: dict[str, Any]
    stated_reason: str
    confidence: float
    trace_id: str
