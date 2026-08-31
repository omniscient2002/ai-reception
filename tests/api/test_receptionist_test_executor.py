from types import SimpleNamespace

import pytest
from sqlalchemy import select

from receptionist.application import receptionist_test_executor as executor
from receptionist.application import receptionist_test_service as test_service
from receptionist.application import receptionist_version_service as version_service
from receptionist.infrastructure.db import engine as db_engine
from receptionist.infrastructure.db.models import ReceptionistTestRun, Tenant


def _config():
    return {
        "name": "Asha",
        "personality": ["Friendly"],
        "languages": ["en-IN"],
        "business_hours": [{"day": "Monday", "open": True, "ranges": [{"start": "09:00", "end": "17:00"}]}],
        "services": [],
    }


async def _make_run(session):
    tenant = Tenant(name="Exec", timezone="Asia/Kolkata")
    session.add(tenant)
    await session.flush()
    await version_service.save_draft(session, tenant.id, _config(), "test")
    published = await version_service.publish(session, tenant.id, "test")
    run = await test_service.create_test_run(session, tenant.id, published.id, "booking", None, "test", "ik-1")
    await session.commit()
    return tenant.id, run.id


async def _read_run(run_id):
    async with db_engine.async_session_factory() as s:
        return (await s.execute(
            select(ReceptionistTestRun).where(ReceptionistTestRun.id == run_id)
        )).scalars().first()


@pytest.mark.asyncio
async def test_executor_llm_unavailable(session, monkeypatch):
    monkeypatch.setattr(executor, "build_agent", lambda settings: None)
    tenant_id, run_id = await _make_run(session)

    await executor.execute_test_run(tenant_id, run_id)

    run = await _read_run(run_id)
    assert run.status == "FAILED"
    assert run.error_code == "TEST_UNAVAILABLE"


@pytest.mark.asyncio
async def test_executor_completes(session, monkeypatch):
    async def _fake_handle_turn(agent, *, system_policy, caller_turn, history=None):
        return SimpleNamespace(
            reply_text="Sure, I can help. Let me check availability.",
            tool_calls=[SimpleNamespace(name="check_availability", arguments="{}")],
            guarded=False,
        )

    monkeypatch.setattr(executor, "build_agent", lambda settings: SimpleNamespace())
    monkeypatch.setattr(executor, "handle_turn", _fake_handle_turn)
    tenant_id, run_id = await _make_run(session)

    await executor.execute_test_run(tenant_id, run_id)

    run = await _read_run(run_id)
    assert run.status == "COMPLETED"
    assert run.result["overall"] == "PASSED"
    assert run.result["score"] == 100
    assert run.result["actions"][0]["tool"] == "check_availability"


@pytest.mark.asyncio
async def test_executor_timeout(session, monkeypatch):
    async def _hang(*args, **kwargs):
        import asyncio
        await asyncio.sleep(120)

    monkeypatch.setattr(executor, "build_agent", lambda settings: SimpleNamespace())
    monkeypatch.setattr(executor, "handle_turn", _hang)
    monkeypatch.setattr(executor, "EXECUTION_TIMEOUT_SECONDS", 0.1)
    tenant_id, run_id = await _make_run(session)

    await executor.execute_test_run(tenant_id, run_id)

    run = await _read_run(run_id)
    assert run.status == "FAILED"
    assert run.error_code == "TIMEOUT"
