from datetime import UTC, datetime
from typing import Any, cast

from sqlalchemy import select

from receptionist.infrastructure.db.models import ReceptionistTestRun, ReceptionistVersion


class ReceptionistTestError(Exception):
    def __init__(self, code: str, message: str, status: int = 400) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status = status


SCENARIOS: dict[str, dict[str, Any]] = {
    "booking": {"label": "Appointment booking", "message": "Hi, I'd like to book a checkup appointment.", "expected_tool": "check_availability"},
    "pricing": {"label": "Pricing question", "message": "How much does a dental cleaning cost?", "expected_tool": "get_service_price"},
    "cancellation": {"label": "Cancellation", "message": "I need to cancel my appointment.", "expected_tool": "cancel_appointment"},
    "reschedule": {"label": "Reschedule", "message": "Can I move my appointment to tomorrow?", "expected_tool": "reschedule_appointment"},
    "transfer": {"label": "Human transfer", "message": "I need to speak to a manager about a billing problem.", "expected_tool": "transfer_to_human"},
    "after_hours": {"label": "After hours", "message": "Hi, I'm calling late in the evening.", "expected_tool": None},
    "unknown": {"label": "Unknown question", "message": "Do you offer Sunday appointments?", "expected_tool": None},
    "custom": {"label": "Custom input", "message": None, "expected_tool": None},
}

TERMINAL = {"COMPLETED", "FAILED", "CANCELLED"}


def scenario_message(scenario_id: str, custom_input: str | None) -> str:
    scenario = SCENARIOS.get(scenario_id)
    if scenario is None:
        raise ReceptionistTestError("SCENARIO_UNKNOWN", "Unknown scenario", 422)
    if scenario_id == "custom":
        if not custom_input or not custom_input.strip():
            raise ReceptionistTestError("TEST_INVALID_INPUT", "Custom input is required", 422)
        return custom_input.strip()
    return cast(str, scenario["message"])


def scenario_label(scenario_id: str) -> str:
    return cast(str, SCENARIOS.get(scenario_id, {}).get("label", scenario_id))


def expected_tool(scenario_id: str) -> str | None:
    return cast(str | None, SCENARIOS.get(scenario_id, {}).get("expected_tool"))


async def create_test_run(
    session: Any, tenant_id: Any, version_id: Any, scenario_id: str,
    custom_input: str | None, actor: str, idempotency_key: str,
) -> ReceptionistTestRun:
    message = scenario_message(scenario_id, custom_input)

    existing = (await session.execute(
        select(ReceptionistTestRun).where(
            ReceptionistTestRun.tenant_id == tenant_id,
            ReceptionistTestRun.idempotency_key == idempotency_key,
        )
    )).scalars().first()
    if existing is not None:
        return cast(ReceptionistTestRun, existing)

    version = (await session.execute(
        select(ReceptionistVersion).where(ReceptionistVersion.id == version_id)
    )).scalars().first()
    if version is None:
        raise ReceptionistTestError("VERSION_NOT_FOUND", "Receptionist version not found", 404)

    run = ReceptionistTestRun(
        tenant_id=tenant_id,
        receptionist_version_id=version_id,
        scenario_id=scenario_id,
        input=message,
        status="QUEUED",
        idempotency_key=idempotency_key,
        created_by=actor,
    )
    session.add(run)
    await session.flush()
    return run


async def get_test_run(session: Any, tenant_id: Any, run_id: Any) -> ReceptionistTestRun | None:
    return cast(
        ReceptionistTestRun | None,
        (await session.execute(
            select(ReceptionistTestRun).where(
                ReceptionistTestRun.id == run_id,
                ReceptionistTestRun.tenant_id == tenant_id,
            )
        )).scalars().first(),
    )


async def list_test_runs(session: Any, tenant_id: Any, limit: int = 50) -> list[ReceptionistTestRun]:
    return cast(
        list[ReceptionistTestRun],
        (await session.execute(
            select(ReceptionistTestRun)
            .where(ReceptionistTestRun.tenant_id == tenant_id)
            .order_by(ReceptionistTestRun.created_at.desc())
            .limit(limit)
        )).scalars().all(),
    )


async def transition(
    session: Any, tenant_id: Any, run_id: Any, to_status: str,
    allowed_from: set[str] | None = None, error_code: str | None = None,
    error_message: str | None = None, result: dict[str, Any] | None = None,
) -> ReceptionistTestRun:
    run = await get_test_run(session, tenant_id, run_id)
    if run is None:
        raise ReceptionistTestError("TEST_NOT_FOUND", "Test run not found", 404)
    if allowed_from is not None and run.status not in allowed_from:
        raise ReceptionistTestError(
            "TEST_INVALID_TRANSITION",
            f"Cannot transition from {run.status} to {to_status}",
            409,
        )
    run.status = to_status
    now = datetime.now(UTC)
    if to_status == "RUNNING":
        run.started_at = now
    elif to_status in TERMINAL:
        run.completed_at = now
    if error_code is not None:
        run.error_code = error_code
        run.error_message = error_message
    if result is not None:
        run.result = result
    await session.flush()
    return run
