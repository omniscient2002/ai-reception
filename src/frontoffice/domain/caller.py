"""Safe caller identity (pure domain).

A caller is resolved only from **verified** identifiers (e.g. an authenticated phone number);
the resolution is explicit about ambiguity. The engine never guesses a caller from weak or
unsafe signals, and never merges distinct customers.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from uuid import UUID


class CallerResolution(str, Enum):
    KNOWN = "KNOWN"          # exactly one caller matches a verified identifier
    UNKNOWN = "UNKNOWN"      # no caller matches
    AMBIGUOUS = "AMBIGUOUS"  # the identifier itself is too weak to be authoritative
    MULTIPLE = "MULTIPLE"    # several callers match the verified identifier


@dataclass(frozen=True)
class Caller:
    caller_id: UUID
    tenant_id: UUID
    identifiers: frozenset[str] = frozenset()


@dataclass(frozen=True)
class CallerResolutionResult:
    resolution: CallerResolution
    callers: tuple[Caller, ...] = ()

    @property
    def single(self) -> Caller | None:
        return self.callers[0] if self.resolution is CallerResolution.KNOWN else None
