"""Self-contained DB fixtures for spine tests.

Deliberately independent of the ``receptionist`` app's conftest: these tests spin up
their own Postgres container and only create the spine tables, so the spine can be
tested in isolation.
"""

from __future__ import annotations

import pytest
import pytest_asyncio
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker
from testcontainers.postgres import PostgresContainer

from spine.infra.db import derive_rls_url, make_engine, make_session_factory
from spine.infra.models import SpineBase
from spine.infra.rls import ROLE, ROLE_PASSWORD, enable_rls


@pytest.fixture(scope="session")
def spine_postgres() -> PostgresContainer:
    with PostgresContainer("postgres:16-alpine") as pg:
        yield pg


@pytest_asyncio.fixture(scope="session")
async def spine_engine(spine_postgres: PostgresContainer) -> AsyncEngine:
    url = spine_postgres.get_connection_url().replace("postgresql+psycopg2", "postgresql+asyncpg")
    engine = make_engine(url)
    async with engine.begin() as conn:
        # The GiST exclusion constraint needs btree_gist for the uuid `=` operator class.
        await conn.execute(text("CREATE EXTENSION IF NOT EXISTS btree_gist"))
        await conn.run_sync(SpineBase.metadata.create_all)
        await enable_rls(conn)
    yield engine
    await engine.dispose()


@pytest_asyncio.fixture(scope="session")
async def spine_rls_session_factory(spine_engine: AsyncEngine):
    """Session factory connecting as the unprivileged ``spine_app_user`` (RLS applies)."""
    rls_url = derive_rls_url(str(spine_engine.url), ROLE, ROLE_PASSWORD)
    rls_engine = make_engine(rls_url)
    yield make_session_factory(rls_engine)
    await rls_engine.dispose()


@pytest_asyncio.fixture
async def spine_session(spine_engine: AsyncEngine):
    async with async_sessionmaker(spine_engine, expire_on_commit=False)() as session:
        await session.execute(text("TRUNCATE TABLE spine_bookings, spine_outbox_events, spine_action_executions, spine_execution_claims, spine_aggregate_versions, spine_effect_state, spine_effect_attempts, spine_integration_configs, spine_webhook_inbox"))
        await session.commit()
        yield session
        await session.rollback()


@pytest_asyncio.fixture
async def spine_session_factory(spine_engine: AsyncEngine):
    async with async_sessionmaker(spine_engine, expire_on_commit=False)() as session:
        await session.execute(text("TRUNCATE TABLE spine_bookings, spine_outbox_events, spine_action_executions, spine_execution_claims, spine_aggregate_versions, spine_effect_state, spine_effect_attempts, spine_integration_configs, spine_webhook_inbox"))
        await session.commit()
    yield make_session_factory(spine_engine)
