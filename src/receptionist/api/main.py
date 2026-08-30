import time
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from pathlib import Path

import structlog
from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException

from receptionist import telemetry
from receptionist.api.routes import admin, agent, agentstream, analytics, health, inbox, live, overview, receptionist, webhooks_razorpay, webhooks_vapi, workspace
from receptionist.config import get_settings
from receptionist.infrastructure.http import close_shared_client
from receptionist.logging import bind_context, clear_context, setup_logging

logger = structlog.get_logger(__name__)

STATIC_DIR = Path(__file__).parent.parent / "static"


def _problem(status: int, title: str, code: str, request_id: str) -> JSONResponse:
    body: dict[str, object] = {
        "type": "about:blank",
        "title": title,
        "status": status,
        "code": code,
        "request_id": request_id,
    }
    trace_id = telemetry.current_trace_id()
    if trace_id:
        body["trace_id"] = trace_id
    return JSONResponse(
        status_code=status,
        content=body,
        headers={"Content-Type": "application/problem+json", "X-Request-Id": request_id},
    )


def create_app() -> FastAPI:
    settings = get_settings()
    telemetry.setup_telemetry(settings)
    setup_logging(settings.log_level)

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        yield
        await close_shared_client()

    app = FastAPI(title="Receptionist API", lifespan=lifespan)
    telemetry.instrument_fastapi(app)
    from receptionist.infrastructure.db import engine as db_engine

    telemetry.instrument_sqlalchemy(db_engine.engine)
    telemetry.instrument_sqlalchemy(db_engine.rls_engine)
    telemetry.instrument_httpx()
    telemetry.instrument_redis()

    @app.exception_handler(StarletteHTTPException)
    async def http_exception_handler(request: Request, exc: StarletteHTTPException) -> JSONResponse:
        ctx = structlog.contextvars.get_contextvars()
        request_id = ctx.get("request_id", str(uuid.uuid4()))
        return _problem(exc.status_code, str(exc.detail), "HTTP_ERROR", request_id)

    @app.exception_handler(Exception)
    async def global_exception_handler(request: Request, exc: Exception) -> JSONResponse:
        ctx = structlog.contextvars.get_contextvars()
        request_id = ctx.get("request_id", str(uuid.uuid4()))
        logger.exception("unhandled_request_error", request_id=request_id, method=request.method, path=request.url.path)
        return _problem(500, "Internal Server Error", "INTERNAL_SERVER_ERROR", request_id)

    from receptionist.domain.rbac import AuthorizationError

    @app.exception_handler(AuthorizationError)
    async def authorization_exception_handler(request: Request, exc: AuthorizationError) -> JSONResponse:
        ctx = structlog.contextvars.get_contextvars()
        request_id = ctx.get("request_id", str(uuid.uuid4()))
        return _problem(403, "Forbidden", "FORBIDDEN", request_id)

    @app.middleware("http")
    async def request_middleware(request: Request, call_next: Callable[[Request], Awaitable[JSONResponse]]) -> JSONResponse:
        request_id = str(uuid.uuid4())
        bind_context(request_id=request_id)
        started = time.perf_counter()

        content_length = request.headers.get("content-length")
        if content_length and int(content_length) > 1024 * 1024:
            clear_context()
            return _problem(413, "Payload Too Large", "PAYLOAD_TOO_LARGE", request_id)

        try:
            response = await call_next(request)
            response.headers["X-Request-Id"] = request_id
            return response
        finally:
            if request.url.path.startswith("/webhooks"):
                telemetry.webhook_processing_ms.record(
                    (time.perf_counter() - started) * 1000,
                    {"path": request.url.path},
                )
            clear_context()

    app.include_router(health.router)
    app.include_router(webhooks_vapi.router)
    app.include_router(webhooks_razorpay.router)
    app.include_router(admin.router)
    app.include_router(overview.router)
    app.include_router(live.router)
    app.include_router(analytics.router)
    app.include_router(inbox.router)
    app.include_router(workspace.router)
    app.include_router(receptionist.router)
    app.include_router(agent.router)
    app.include_router(agentstream.router)

    if STATIC_DIR.exists():
        app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

        @app.get("/", include_in_schema=False)
        async def dashboard_index() -> FileResponse:
            return FileResponse(STATIC_DIR / "index.html")

    return app

app = create_app()
