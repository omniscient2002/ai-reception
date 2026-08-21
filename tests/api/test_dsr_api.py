import pytest
from sqlalchemy import select

from receptionist.api import auth as auth_module
from receptionist.infrastructure.db import engine as db_engine
from receptionist.infrastructure.db.models import Membership, OutboxEvent, User


@pytest.mark.asyncio
async def test_dsr_submit_and_list_as_admin(client, seeded, make_api_key):
    key = await make_api_key(seeded["tenant_id"])
    headers = {"X-Admin-Key": key["plaintext"]}

    response = await client.post("/v1/admin/dsr", headers=headers, json={
        "kind": "erasure", "subject_type": "customer", "subject_id": str(seeded["tenant_id"]),
    })
    assert response.status_code == 200
    request_id = response.json()["id"]

    listing = await client.get("/v1/admin/dsr", headers=headers)
    assert listing.status_code == 200
    assert any(i["id"] == request_id for i in listing.json()["items"])

    async with db_engine.async_session_factory() as session:
        outbox = (await session.execute(select(OutboxEvent).where(
            OutboxEvent.type == "DsrRequested@v1", OutboxEvent.dedupe_key == f"dsr:{request_id}",
        ))).scalars().first()
        assert outbox is not None


@pytest.mark.asyncio
async def test_dsr_forbidden_without_auth(client, seeded):
    response = await client.post("/v1/admin/dsr", json={
        "kind": "erasure", "subject_type": "customer", "subject_id": str(seeded["tenant_id"]),
    })
    assert response.status_code == 401


@pytest.mark.asyncio
async def test_dsr_forbidden_for_viewer_role(client, seeded, monkeypatch):
    async with db_engine.async_session_factory() as session:
        user = User(subject="viewer-1", email="v@example.com")
        session.add(user)
        await session.flush()
        session.add(Membership(tenant_id=seeded["tenant_id"], user_id=user.id, role="viewer"))
        await session.commit()

    from receptionist.ports.identity import IdentityClaims

    class StubProvider:
        async def verify_access_token(self, token):
            return IdentityClaims(subject="viewer-1", email="v@example.com", issuer="s", audience="s", expires_at=0)

    monkeypatch.setattr(auth_module, "build_identity_provider", lambda settings: StubProvider())

    response = await client.post(
        "/v1/admin/dsr",
        headers={"Authorization": "Bearer x"},
        json={"kind": "erasure", "subject_type": "customer", "subject_id": str(seeded["tenant_id"])},
    )
    assert response.status_code == 403
