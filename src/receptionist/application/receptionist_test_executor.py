import asyncio
from datetime import UTC, datetime
from datetime import time as dtime
from types import SimpleNamespace
from typing import Any

from sqlalchemy import select, update

from receptionist.application import receptionist_test_service as service
from receptionist.composition import build_agent
from receptionist.config import get_settings
from receptionist.conversation.agent import handle_turn
from receptionist.conversation.policy import build_system_policy
from receptionist.infrastructure.db import engine as db_engine
from receptionist.infrastructure.db.models import ReceptionistTestRun, ReceptionistVersion

EXECUTION_TIMEOUT_SECONDS = 60.0
_DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]


def _policy_from_config(config: dict[str, Any], now_utc: datetime) -> str:
    """Render the real system policy from a version config snapshot, so a test
    exercises the same prompt-construction path as production."""
    tenant = SimpleNamespace(timezone=config.get("timezone") or "Asia/Kolkata")
    business = SimpleNamespace(
        name=config.get("business_name") or config.get("name") or "Your business",
        address={"line1": ""},
    )
    personality = config.get("personality") or ["Friendly"]
    persona = personality[0] if isinstance(personality, list) else str(personality)
    languages: list[str] = []
    for lang in config.get("languages") or ["en-IN"]:
        if isinstance(lang, str):
            languages.append(lang)
        else:
            languages.append(str(lang.get("label") or lang.get("code") or "en-IN"))
    agent = SimpleNamespace(persona=persona, languages=languages)

    services = [
        SimpleNamespace(
            name=s.get("name", "Service"), duration_min=s.get("duration_min", 30),
            price_paise=s.get("price_paise"),
        )
        for s in config.get("services") or []
        if isinstance(s, dict)
    ]

    hours: list[SimpleNamespace] = []
    for bh in config.get("business_hours") or []:
        day = bh.get("day")
        if day not in _DAYS or not bh.get("open"):
            continue
        for r in bh.get("ranges") or []:
            try:
                start = dtime.fromisoformat(r["start"])
                end = dtime.fromisoformat(r["end"])
            except (KeyError, ValueError):
                continue
            hours.append(SimpleNamespace(weekday=_DAYS.index(day), start_time=start, end_time=end, doctor_id=None))

    return build_system_policy(
        tenant=tenant, business=business, agent=agent, services=services,
        doctors=[], hours=hours, holidays=[], now_utc=now_utc,
    )


def _evaluate(scenario_id: str, reply_text: str | None, tool_calls: list[Any], latency_ms: int) -> dict[str, Any]:
    checks: list[dict[str, Any]] = []
    checks.append({
        "name": "response_produced", "status": "PASS" if reply_text else "FAIL",
        "expected": "a spoken reply", "actual": reply_text or "",
    })
    expected = service.expected_tool(scenario_id)
    if expected:
        selected = [tc.name for tc in tool_calls]
        checks.append({
            "name": "expected_tool_selected", "status": "PASS" if expected in selected else "FAIL",
            "expected": expected, "actual": selected,
        })
    passed = sum(1 for c in checks if c["status"] == "PASS")
    score = round(passed / len(checks) * 100) if checks else 0
    overall = "PASSED" if passed == len(checks) else "FAILED"
    return {
        "overall": overall,
        "score": score,
        "checks": checks,
        "latency_ms": latency_ms,
    }


async def _load(session: Any, tenant_id: Any, run_id: Any) -> tuple[ReceptionistTestRun | None, ReceptionistVersion | None]:
    run = (await session.execute(
        select(ReceptionistTestRun).where(
            ReceptionistTestRun.id == run_id, ReceptionistTestRun.tenant_id == tenant_id,
        )
    )).scalars().first()
    if run is None:
        return None, None
    version = (await session.execute(
        select(ReceptionistVersion).where(ReceptionistVersion.id == run.receptionist_version_id)
    )).scalars().first()
    return run, version


async def _fail(tenant_id: Any, run_id: Any, code: str, message: str) -> None:
    async with db_engine.async_session_factory() as session:
        await session.execute(
            update(ReceptionistTestRun)
            .where(ReceptionistTestRun.id == run_id, ReceptionistTestRun.tenant_id == tenant_id)
            .values(status="FAILED", error_code=code, error_message=message, completed_at=datetime.now(UTC))
        )
        await session.commit()


async def execute_test_run(tenant_id: Any, run_id: Any) -> None:
    """Background executor. Runs the exact version snapshot through the real turn
    engine with sandboxed (no side-effect) semantics, evaluates deterministically,
    and persists the authoritative result."""
    started = datetime.now(UTC)
    async with db_engine.async_session_factory() as session:
        run, version = await _load(session, tenant_id, run_id)
        if run is None:
            return
        await session.execute(
            update(ReceptionistTestRun)
            .where(ReceptionistTestRun.id == run_id, ReceptionistTestRun.tenant_id == tenant_id)
            .values(status="RUNNING", started_at=started)
        )
        await session.commit()
        config = version.config if version is not None else {}

    agent = build_agent(get_settings())
    if agent is None:
        await _fail(tenant_id, run_id, "TEST_UNAVAILABLE", "No LLM provider is configured")
        return

    try:
        policy = _policy_from_config(config, datetime.now(UTC))
        caller_turn = run.input or ""
        turn = await asyncio.wait_for(
            handle_turn(agent, system_policy=policy, caller_turn=caller_turn, history=[]),
            timeout=EXECUTION_TIMEOUT_SECONDS,
        )
        latency_ms = int((datetime.now(UTC) - started).total_seconds() * 1000)
        evaluation = _evaluate(run.scenario_id, turn.reply_text, turn.tool_calls, latency_ms)
        result = {
            **evaluation,
            "scenario": run.scenario_id,
            "summary": turn.reply_text or "",
            "transcript": [
                {"speaker": "caller", "text": caller_turn},
                {"speaker": "ai", "text": turn.reply_text or ""},
            ],
            "actions": [
                {"tool": tc.name, "arguments": tc.arguments} for tc in turn.tool_calls
            ],
            "guarded": turn.guarded,
            "execution_mode": "TEST",
        }
        async with db_engine.async_session_factory() as session:
            await session.execute(
                update(ReceptionistTestRun)
                .where(ReceptionistTestRun.id == run_id, ReceptionistTestRun.tenant_id == tenant_id)
                .values(status="COMPLETED", result=result, completed_at=datetime.now(UTC))
            )
            await session.commit()
    except TimeoutError:
        await _fail(tenant_id, run_id, "TIMEOUT", "Test execution timed out")
    except Exception as exc:  # noqa: BLE001
        await _fail(tenant_id, run_id, "TEST_EXECUTION_FAILED", str(exc)[:300])
