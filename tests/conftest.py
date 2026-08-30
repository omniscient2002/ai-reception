import uuid
from datetime import UTC, datetime, timedelta

import pytest
import pytest_asyncio
from alembic import command
from alembic.config import Config
from httpx import ASGITransport, AsyncClient
from opentelemetry.sdk.metrics.export import InMemoryMetricReader
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from sqlalchemy import text
from sqlalchemy.dialects.postgresql.ranges import Range
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from testcontainers.postgres import PostgresContainer
from testcontainers.redis import RedisContainer

# Telemetry must be initialized once per process BEFORE the first create_app()
# (OTel global providers are set-once). Doing it here gives the whole test
# session in-memory exporters for span/metric assertions.
from receptionist import telemetry
from receptionist.config import get_settings

TEST_SPAN_EXPORTER = InMemorySpanExporter()
TEST_METRIC_READER = InMemoryMetricReader()
telemetry.setup_telemetry(
    get_settings(),
    extra_span_processors=(SimpleSpanProcessor(TEST_SPAN_EXPORTER),),
    extra_metric_readers=(TEST_METRIC_READER,),
)

from receptionist.api.main import create_app  # noqa: E402
from receptionist.infrastructure.db import engine as db_engine  # noqa: E402
from receptionist.infrastructure.db.models import (  # noqa: E402
    Appointment,
    Business,
    Customer,
    Doctor,
    Service,
    Tenant,
)


async def mk_tenant_with_data(session, name: str) -> dict[str, uuid.UUID]:
    """Seed a tenant with business/doctor/service/customer/appointment."""
    tenant = Tenant(name=name, timezone="Asia/Kolkata")
    session.add(tenant)
    await session.flush()
    business = Business(tenant_id=tenant.id, name=f"{name} Biz")
    session.add(business)
    await session.flush()
    doctor = Doctor(tenant_id=tenant.id, business_id=business.id, full_name=f"Dr {name}")
    session.add(doctor)
    await session.flush()
    service = Service(tenant_id=tenant.id, name=f"{name} Cleaning", duration_min=30)
    session.add(service)
    await session.flush()
    customer = Customer(tenant_id=tenant.id, full_name=f"{name} Patient", phone_e164=f"+919{uuid.uuid4().int % 10**9:09d}")
    session.add(customer)
    await session.flush()
    start = datetime.now(UTC).replace(microsecond=0) + timedelta(days=1)
    appointment = Appointment(
        tenant_id=tenant.id, business_id=business.id, customer_id=customer.id,
        doctor_id=doctor.id, service_id=service.id,
        slot=Range(start, start + timedelta(minutes=30), bounds="[)"),
        start_at=start, end_at=start + timedelta(minutes=30),
        appointment_day=start.date(),
        confirmation_code=f"{name[:2].upper()}1234",
    )
    session.add(appointment)
    await session.flush()
    await session.commit()
    return {
        "tenant_id": tenant.id, "business_id": business.id, "doctor_id": doctor.id,
        "service_id": service.id, "customer_id": customer.id, "appointment_id": appointment.id,
    }


# --- JWT test helpers (dashboard identity plane contract tests) ---

TEST_ISSUER = "https://cognito-idp.ap-south-1.amazonaws.com/testpool"
TEST_AUDIENCE = "receptionist-dashboard"
TEST_JWKS_URI = "https://cognito.example/.well-known/jwks.json"


def make_rsa_keypair():
    from cryptography.hazmat.primitives.asymmetric import rsa

    return rsa.generate_private_key(public_exponent=65537, key_size=2048)


def rsa_jwk(private_key, kid: str) -> dict:
    from jwt.utils import base64url_encode

    pub = private_key.public_key().public_numbers()
    n = pub.n.to_bytes((pub.n.bit_length() + 7) // 8, "big")
    e = pub.e.to_bytes((pub.e.bit_length() + 7) // 8, "big")
    return {
        "kty": "RSA", "use": "sig", "alg": "RS256", "kid": kid,
        "n": base64url_encode(n).decode("ascii"), "e": base64url_encode(e).decode("ascii"),
    }


def sign_jwt(private_key, *, sub="user-1", email="a@example.com", issuer=TEST_ISSUER,
             audience=TEST_AUDIENCE, kid="test-kid", exp=None) -> str:
    import time

    import jwt

    payload = {
        "sub": sub, "email": email, "iss": issuer, "aud": audience,
        "exp": exp if exp is not None else int(time.time()) + 3600,
    }
    return jwt.encode(payload, private_key, algorithm="RS256", headers={"kid": kid})


@pytest_asyncio.fixture
async def make_api_key(_setup_db):
    async def _make(tenant_id: uuid.UUID, name: str = "test-key") -> dict[str, object]:
        from receptionist.application.api_key_service import create_api_key

        async with _setup_db() as session:
            row, plaintext = await create_api_key(session, tenant_id=tenant_id, name=name)
            await session.commit()
            return {"plaintext": plaintext, "key_id": row.id}

    return _make


@pytest.fixture(scope="session")
def postgres_container():
    with PostgresContainer("postgres:16-alpine") as postgres:
        yield postgres

@pytest.fixture(scope="session")
def redis_container():
    with RedisContainer("redis:7-alpine") as redis:
        yield redis

@pytest.fixture(scope="session")
def settings(postgres_container, redis_container):
    settings = get_settings()
    # Replace driver from psycopg2 to asyncpg
    db_url = postgres_container.get_connection_url().replace("postgresql+psycopg2", "postgresql+asyncpg")
    settings.database_url = db_url
    settings.redis_url = f"redis://{redis_container.get_container_host_ip()}:{redis_container.get_exposed_port(6379)}/0"
    # The whole suite runs against one Redis in a short window; the production
    # admin rate limit (60/min) is legitimately exceeded across many tests, so
    # raise it for the test environment only.
    settings.admin_rate_limit_per_minute = 100_000
    settings.webhook_rate_limit_per_minute = 100_000
    return settings

@pytest.fixture(scope="session")
async def _setup_db(settings):
    # Run alembic migrations
    alembic_cfg = Config("db/alembic.ini")
    alembic_cfg.set_main_option("script_location", "db/migrations")
    alembic_cfg.set_main_option("sqlalchemy.url", settings.database_url)
    
    # We must run it synchronously, so we run it in a thread or block
    def run_migrations():
        command.upgrade(alembic_cfg, "head")
        
    import asyncio
    await asyncio.to_thread(run_migrations)
    
    # Create engine for tests
    engine = create_async_engine(settings.database_url, pool_size=5, max_overflow=5)
    async_session_factory = async_sessionmaker(engine, expire_on_commit=False)

    db_engine.engine = engine
    db_engine.async_session_factory = async_session_factory

    # RLS engine connects as the unprivileged app_user role created by
    # migration 0002, so row-level security actually applies in tests.
    rls_url = db_engine.derive_rls_url(
        settings.database_url, settings.app_user_password.get_secret_value()
    )
    rls_engine = create_async_engine(rls_url, pool_size=5, max_overflow=5)
    db_engine.rls_engine = rls_engine
    db_engine.rls_async_session_factory = async_sessionmaker(rls_engine, expire_on_commit=False)

    yield async_session_factory

    await rls_engine.dispose()
    await engine.dispose()

@pytest_asyncio.fixture
async def session(_setup_db):
    # Truncate tables for each test. tenants CASCADE handles all tenant-scoped
    # tables; the tenant-less tables (no FK to tenants) must be listed explicitly.
    async with _setup_db() as s:
        await s.execute(text(
            "TRUNCATE TABLE tenants, users, processed_events, webhook_inbox, "
            "security_events, external_resource_mappings, usage_records CASCADE;"
        ))
        await s.commit()

    async with _setup_db() as s:
        yield s

@pytest_asyncio.fixture
async def redis(settings):
    from receptionist.infrastructure.redis_client import RedisClient
    client = RedisClient.from_url(settings.redis_url)
    yield client
    await client._client.flushdb()
    await client._client.aclose()

@pytest.fixture
def app(settings):
    return create_app()

@pytest_asyncio.fixture
async def client(app):
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        yield c

@pytest_asyncio.fixture
async def seeded(session):
    from scripts.seed_demo import seed
    await seed()
    # return ids... we can fetch them
    from sqlalchemy import select

    from receptionist.infrastructure.db.models import Tenant
    res = await session.execute(select(Tenant.id))
    tenant_id = res.scalars().first()
    return {"tenant_id": tenant_id}
