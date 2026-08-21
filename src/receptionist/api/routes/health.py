import asyncio

from fastapi import APIRouter, Response
from sqlalchemy import text

from receptionist.config import get_settings
from receptionist.infrastructure.db.engine import async_session_factory
from receptionist.infrastructure.redis_client import RedisClient

router = APIRouter(prefix="/health", tags=["health"])

@router.get("/live")
async def live() -> dict[str, str]:
    return {"status": "ok"}

@router.get("/ready")
async def ready(response: Response) -> dict[str, str]:
    settings = get_settings()
    status = {"postgres": "ok", "redis": "ok"}
    all_ok = True

    try:
        async with async_session_factory() as session:
            async with asyncio.timeout(0.5):
                await session.execute(text("SELECT 1"))
    except Exception:
        status["postgres"] = "error"
        all_ok = False

    try:
        redis_client = RedisClient.from_url(settings.redis_url)
        async with asyncio.timeout(0.5):
            await redis_client.ping()
    except Exception:
        status["redis"] = "error"
        all_ok = False

    if not all_ok:
        response.status_code = 503

    return status
