"""Self-contained DB fixtures for front-office tests (own Postgres + RLS role)."""

from __future__ import annotations

import pytest
import pytest_asyncio
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker
from testcontainers.postgres import PostgresContainer

from frontoffice.infra.models import FrontOfficeBase
from frontoffice.infra.rls import ROLE, ROLE_PASSWORD, derive_rls_url, enable_rls, make_engine, make_session_factory

_TABLES = "fo_conversations, fo_conversation_events, fo_knowledge, fo_callers, fo_business_configs"


@pytest.fixture(scope="session")
def fo_postgres() -> PostgresContainer:
    with PostgresContainer("postgres:16-alpine") as pg:
        yield pg


@pytest_asyncio.fixture(scope="session")
async def fo_engine(fo_postgres: PostgresContainer) -> AsyncEngine:
    url = fo_postgres.get_connection_url().replace("postgresql+psycopg2", "postgresql+asyncpg")
    engine = make_engine(url)
    async with engine.begin() as conn:
        await conn.run_sync(FrontOfficeBase.metadata.create_all)
        await enable_rls(conn)
    yield engine
    await engine.dispose()


@pytest_asyncio.fixture(scope="session")
async def fo_rls_session_factory(fo_engine: AsyncEngine):
    rls_url = derive_rls_url(str(fo_engine.url), ROLE, ROLE_PASSWORD)
    rls_engine = make_engine(rls_url)
    yield make_session_factory(rls_engine)
    await rls_engine.dispose()


@pytest_asyncio.fixture
async def fo_session_factory(fo_engine: AsyncEngine):
    async with async_sessionmaker(fo_engine, expire_on_commit=False)() as session:
        await session.execute(text(f"TRUNCATE TABLE {_TABLES}"))
        await session.commit()
    yield make_session_factory(fo_engine)
