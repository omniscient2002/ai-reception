"""Normalize raw LLM JSON arguments into typed spine arguments.

The LLM emits JSON (strings); the spine expects typed values (``UUID``, ``TimeWindow``).
This is the normalization boundary of "the AI is untrusted input": model output becomes
validated typed input, or is left raw so the Decision Engine rejects it cleanly
(``INVALID_ARGUMENTS``) rather than crashing.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from spine.domain.time import TimeWindow


def normalize_booking_create(arguments: dict[str, Any]) -> dict[str, Any]:
    """Convert ``booking.create`` JSON args → typed args (``UUID`` + tz-aware ``TimeWindow``).

    Returns the raw arguments unchanged if normalization fails (e.g. a naive timestamp),
    so the spine rejects them safely rather than raising.
    """
    resource_id = arguments.get("resource_id")
    window = arguments.get("window")
    try:
        rid = UUID(str(resource_id))
        start = datetime.fromisoformat(str(window["start"]))  # type: ignore[index]
        end = datetime.fromisoformat(str(window["end"]))  # type: ignore[index]
        return {"resource_id": rid, "window": TimeWindow(start, end)}
    except (ValueError, TypeError, KeyError, AttributeError):
        return arguments
