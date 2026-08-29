"""Truthful degraded-response ladder (Phase 11).

When a stage of the voice pipeline fails or would miss its deadline, the system must never
speak a fabricated result — it speaks a truthful, non-committal phrase. The ladder is ordered
cheapest/safest first: a valid response, else a cached/template reply, else a truthful filler,
else human handoff. This module provides the truthful filler/reply phrases; the *ladder
ordering* is enforced by the pipeline (Phase 13) and the latency controller (Phase 12).
"""

from __future__ import annotations

_FILLER = "One moment, please."

_REPLIES: dict[str, str] = {
    "stt": "I'm sorry, I didn't catch that. Could you say it again?",
    "llm": _FILLER,
    "tts": "I'm having trouble right now — a member of our team will help you shortly.",
    "deadline": "I'm still checking — please give me just a moment.",
}

HANDOFF_REPLY = "I'll connect you with a member of our team."


def degraded_reply(stage: str) -> str:
    """Return a truthful, non-committal reply for a failed or slow pipeline stage.

    Stages: ``stt``, ``llm``, ``tts``, ``deadline``. Unknown stages fall back to the filler.
    """
    return _REPLIES.get(stage, _FILLER)
