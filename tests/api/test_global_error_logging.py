"""Regression: the global 500 handler logs the exception (was silent)."""
import pytest
from fastapi import Request
from httpx import ASGITransport, AsyncClient

from receptionist.api import main


@pytest.mark.asyncio
async def test_global_handler_logs_exception(app, monkeypatch):
    async def boom(_request: Request):
        raise RuntimeError("boom")

    app.add_api_route("/__boom__", boom, methods=["GET"])

    logged: list[tuple[str, dict]] = []

    class Recorder:
        def exception(self, event, **kw):
            logged.append((event, kw))

    monkeypatch.setattr(main, "logger", Recorder())

    # raise_app_exceptions=False so Starlette's post-handler re-raise for ASGI
    # server logging does not propagate into the test client.
    transport = ASGITransport(app=app, raise_app_exceptions=False)
    async with AsyncClient(transport=transport, base_url="http://test") as c:
        resp = await c.get("/__boom__")
    assert resp.status_code == 500
    assert any(event == "unhandled_request_error" for event, _ in logged)
