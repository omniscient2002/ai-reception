import uuid

import pytest
import pytest_asyncio
from sqlalchemy import text

from receptionist.api import auth as auth_module
from receptionist.infrastructure.db import engine as db_engine
from receptionist.infrastructure.db.models import Membership, User
from receptionist.ports.identity import IdentityClaims
from tests.conftest import mk_tenant_with_data


class StubIdentityProvider:
    def __init__(self, subject: str = "user-1", email: str = "a@example.com") -> None:
        self._subject = subject
        self._email = email

    async def verify_access_token(self, token: str) -> IdentityClaims:
        return IdentityClaims(
            subject=self._subject, email=self._email,
            issuer="stub", audience="stub", expires_at=0,
        )


async def _seed_user_and_membership(tenant_id: uuid.UUID, *, subject: str = "user-1",
                                    role: str = "owner") -> uuid.UUID:
    async with db_engine.async_session_factory() as session:
        user = User(subject=subject, email=f"{subject}@example.com")
        session.add(user)
        await session.flush()
        session.add(Membership(tenant_id=tenant_id, user_id=user.id, role=role))
        await session.commit()
        return user.id


@pytest_asyncio.fixture
async def seeded_tenant(_setup_db):
    async with _setup_db() as s:
        await s.execute(text("TRUNCATE TABLE tenants, users CASCADE;"))
        await s.commit()
    async with _setup_db() as s:
        t = await mk_tenant_with_data(s, "JWTClinic")
    return t


@pytest_asyncio.fixture
async def stub_provider(monkeypatch):
    monkeypatch.setattr(auth_module, "build_identity_provider", lambda settings: StubIdentityProvider())


@pytest.mark.asyncio
async def test_jwt_owner_can_list_appointments(client, seeded_tenant, stub_provider):
    await _seed_user_and_membership(seeded_tenant["tenant_id"], role="owner")
    response = await client.get("/v1/admin/appointments", headers={"Authorization": "Bearer fake.token"})
    assert response.status_code == 200
    items = response.json()["items"]
    assert len(items) == 1
    assert items[0]["id"] == str(seeded_tenant["appointment_id"])


@pytest.mark.asyncio
async def test_jwt_viewer_cannot_cancel(client, seeded_tenant, stub_provider):
    await _seed_user_and_membership(seeded_tenant["tenant_id"], role="viewer")
    response = await client.post(
        f"/v1/admin/appointments/{seeded_tenant['appointment_id']}/cancel",
        headers={"Authorization": "Bearer fake.token"},
    )
    assert response.status_code == 403


@pytest.mark.asyncio
async def test_jwt_staff_can_cancel(client, seeded_tenant, stub_provider):
    await _seed_user_and_membership(seeded_tenant["tenant_id"], role="staff")
    response = await client.post(
        f"/v1/admin/appointments/{seeded_tenant['appointment_id']}/cancel",
        headers={"Authorization": "Bearer fake.token"},
    )
    assert response.status_code == 200
    assert response.json()["status"] == "CANCELLED"


@pytest.mark.asyncio
async def test_jwt_no_membership_forbidden(client, seeded_tenant, stub_provider):
    async with db_engine.async_session_factory() as session:
        user = User(subject="user-1", email="nomembership@example.com")
        session.add(user)
        await session.commit()
    response = await client.get("/v1/admin/appointments", headers={"Authorization": "Bearer fake.token"})
    assert response.status_code == 403


@pytest.mark.asyncio
async def test_jwt_disabled_when_no_provider(client, seeded_tenant, monkeypatch):
    monkeypatch.setattr(auth_module, "build_identity_provider", lambda settings: None)
    response = await client.get("/v1/admin/appointments", headers={"Authorization": "Bearer fake.token"})
    assert response.status_code == 401


@pytest.mark.asyncio
async def test_jwt_unknown_subject_forbidden(client, seeded_tenant, stub_provider):
    response = await client.get("/v1/admin/appointments", headers={"Authorization": "Bearer fake.token"})
    assert response.status_code == 403


@pytest.mark.asyncio
async def test_jwt_multi_membership_requires_tenant_header(client, _setup_db, monkeypatch):
    async with _setup_db() as s:
        await s.execute(text("TRUNCATE TABLE tenants, users CASCADE;"))
        await s.commit()
    async with _setup_db() as s:
        a = await mk_tenant_with_data(s, "TenantA")
        b = await mk_tenant_with_data(s, "TenantB")

    async with db_engine.async_session_factory() as session:
        user = User(subject="multi-user", email="multi@example.com")
        session.add(user)
        await session.flush()
        session.add(Membership(tenant_id=a["tenant_id"], user_id=user.id, role="owner"))
        session.add(Membership(tenant_id=b["tenant_id"], user_id=user.id, role="owner"))
        await session.commit()

    monkeypatch.setattr(
        auth_module, "build_identity_provider",
        lambda settings: StubIdentityProvider(subject="multi-user"),
    )

    ambiguous = await client.get("/v1/admin/appointments", headers={"Authorization": "Bearer x"})
    assert ambiguous.status_code == 400

    selected = await client.get(
        "/v1/admin/appointments",
        headers={"Authorization": "Bearer x", "X-Tenant-Id": str(a["tenant_id"])},
    )
    assert selected.status_code == 200
    assert selected.json()["items"][0]["id"] == str(a["appointment_id"])

    mismatch = await client.get(
        "/v1/admin/appointments",
        headers={"Authorization": "Bearer x", "X-Tenant-Id": str(uuid.uuid4())},
    )
    assert mismatch.status_code == 403
