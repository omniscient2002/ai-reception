import uuid
from typing import Any

from receptionist.application.uow import UnitOfWork
from receptionist.config import Settings, get_settings
from receptionist.infrastructure.db import engine as db_engine
from receptionist.infrastructure.rate_limit import RateLimiter
from receptionist.infrastructure.redis_client import RedisClient


def settings_dependency() -> Settings:
    return get_settings()


def session_factory() -> Any:
    return db_engine.async_session_factory


def uow_factory() -> UnitOfWork:
    return UnitOfWork(db_engine.async_session_factory)


def rls_uow_factory(tenant_id: uuid.UUID) -> UnitOfWork:
    """Unit of work confined to one tenant by Postgres row-level security."""
    return UnitOfWork(db_engine.rls_async_session_factory, tenant_id=tenant_id)


def rls_session_factory() -> Any:
    return db_engine.rls_async_session_factory


def redis_dependency() -> RedisClient:
    return RedisClient.from_url(get_settings().redis_url)


def rate_limiter_dependency() -> RateLimiter:
    return RateLimiter(RedisClient.from_url(get_settings().redis_url))


async def close_redis(client: RedisClient) -> None:
    await client.close()
