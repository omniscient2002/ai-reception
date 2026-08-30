"""Demo-data hygiene: transition stale in-progress calls to a terminal state.

The 100-concurrent-booking simulator and early AgentStream test runs left calls
stuck in RINGING/ACTIVE forever, which makes live-call counts and answer-rate
metrics misleading. This one-off marks calls that have been non-terminal for
longer than a threshold as FAILED (never connected, stuck ringing) or ENDED
(connected but never closed).

Run:  PYTHONPATH=src python scripts/cleanup_stuck_calls.py
"""
import asyncio
from datetime import UTC, datetime, timedelta

from sqlalchemy import select, update

from receptionist.config import get_settings
from receptionist.infrastructure.db import engine as db_engine
from receptionist.infrastructure.db.models import Call

STALE_AFTER_HOURS = 6
_LIVE = frozenset({"RINGING", "ACTIVE", "TRANSFERRING", "ENDING"})


async def cleanup() -> int:
    now = datetime.now(UTC)
    cutoff = now - timedelta(hours=STALE_AFTER_HOURS)
    async with db_engine.async_session_factory() as session:
        rows = (await session.execute(
            select(Call.id, Call.status, Call.started_at).where(
                Call.status.in_(_LIVE),
                Call.started_at < cutoff,
            )
        )).all()
        for call_id, status, started_at in rows:
            terminal = "FAILED" if status == "RINGING" else "ENDED"
            ended = started_at if started_at is not None else now
            duration = (
                max(0, int((ended - started_at).total_seconds()))
                if started_at is not None
                else None
            )
            await session.execute(
                update(Call)
                .where(Call.id == call_id)
                .values(status=terminal, ended_at=ended, duration_seconds=duration)
            )
        await session.commit()
        return len(rows)


async def main() -> None:
    get_settings()
    count = await cleanup()
    print(f"Marked {count} stale in-progress calls as terminal.")


if __name__ == "__main__":
    asyncio.run(main())
