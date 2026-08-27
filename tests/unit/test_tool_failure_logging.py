"""Regression: tool execution failures are logged, not swallowed silently.

§6.8 documented that a tool raising inside execute_tool was returned as
UNAVAILABLE with no log line; this test pins the structlog exception call.
"""
from datetime import UTC, datetime
from types import SimpleNamespace
from uuid import uuid4

import pytest
from pydantic import BaseModel

from receptionist import telemetry
from receptionist.application.dto import ToolStatus
from receptionist.config import get_settings
from receptionist.conversation.tools import router
from receptionist.conversation.tools.schemas import ToolContext


class _EmptyArgs(BaseModel):
    pass


class _NoResults:
    def scalars(self):
        return self

    def first(self):
        return None


class _FakeSession:
    async def execute(self, _stmt):
        return _NoResults()


class _FakeUow:
    async def __aenter__(self):
        return self

    async def __aexit__(self, *_a):
        return False

    @property
    def session(self):
        return _FakeSession()


class _FakeUowFactory:
    def __call__(self):
        return _FakeUow()


def _ctx() -> ToolContext:
    return ToolContext(
        tenant_id=uuid4(), agent_id=uuid4(), business_id=uuid4(),
        call_id=uuid4(), conversation_id=uuid4(),
        caller_phone_e164=None, now_utc=datetime.now(UTC),
    )


@pytest.mark.asyncio
async def test_execute_tool_logs_failure(monkeypatch):
    telemetry.setup_telemetry(get_settings())

    async def boom(ctx, args, uow_factory, redis, settings):
        raise RuntimeError("boom")

    monkeypatch.setattr(router, "TOOLS", [SimpleNamespace(name="test_fail", args_model=_EmptyArgs)])
    monkeypatch.setattr(router, "HANDLERS", {"test_fail": boom})

    logged: list[tuple[str, dict]] = []

    class Recorder:
        def exception(self, event, **kw):
            logged.append((event, kw))

    monkeypatch.setattr(router, "logger", Recorder())

    result = await router.execute_tool(
        ctx=_ctx(), tool_name="test_fail", raw_args={},
        uow_factory=_FakeUowFactory(), redis=None, settings=None,
    )
    assert result.status is ToolStatus.UNAVAILABLE
    assert result.error_code == "TOOL_UNAVAILABLE"
    assert any(event == "tool_execution_failed" and "tool_name" in kw for event, kw in logged)
