"""Turn identity (Phase 13): the version tuple that stamps every speculative artifact.

``call_id + turn_id + hypothesis_id + transcript_version + generation_id`` — any artifact whose
identity does not match the current turn is stale and must be discarded before it reaches
playback or effects. Speculation produces *utterances only*; a stale draft is dropped by
identity comparison, never by timing hope.
"""

from __future__ import annotations

from dataclasses import dataclass, replace


@dataclass(frozen=True)
class TurnIdentity:
    call_id: str
    turn_id: str
    hypothesis_id: str = "root"
    transcript_version: int = 0
    generation_id: int = 0

    def next_generation(self) -> TurnIdentity:
        """A new speculative generation within the same turn/hypothesis."""
        return replace(self, generation_id=self.generation_id + 1)

    def new_hypothesis(self, hypothesis_id: str) -> TurnIdentity:
        """A new STT hypothesis (the transcript changed) — bumps the transcript version."""
        return replace(self, hypothesis_id=hypothesis_id, transcript_version=self.transcript_version + 1)

    def same_turn(self, other: TurnIdentity) -> bool:
        """True if ``other`` belongs to the same call + turn (regardless of generation)."""
        return self.call_id == other.call_id and self.turn_id == other.turn_id

    def is_stale(self, other: TurnIdentity) -> bool:
        """True if ``other`` differs from ``self`` (different turn/hypothesis/generation)."""
        return self != other
