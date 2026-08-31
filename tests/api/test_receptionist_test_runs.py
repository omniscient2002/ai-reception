import pytest


def _config(name="Asha"):
    return {
        "name": name,
        "personality": ["Friendly"],
        "languages": ["en-IN"],
        "business_hours": [
            {"day": "Monday", "open": True, "ranges": [{"start": "09:00", "end": "17:00"}]},
        ],
        "services": [],
    }


async def _seed_version(session, client, key_plaintext, name="Asha"):
    await client.put("/v1/admin/receptionist/draft", json={"config": _config(name)}, headers={"X-Admin-Key": key_plaintext})
    version = (await client.post("/v1/admin/receptionist/publish", headers={"X-Admin-Key": key_plaintext})).json()
    return version["id"]


@pytest.fixture
def no_execute(monkeypatch):
    async def _noop(tenant_id, run_id):
        return None

    monkeypatch.setattr("receptionist.api.routes.receptionist.receptionist_test_executor.execute_test_run", _noop)


@pytest.mark.asyncio
async def test_test_runs_require_key(client):
    assert (await client.get("/v1/admin/receptionist/test-runs")).status_code == 401
    assert (await client.post("/v1/admin/receptionist/test-runs", json={})).status_code == 401


@pytest.mark.asyncio
async def test_create_test_run(session, client, make_api_key, no_execute):
    from receptionist.infrastructure.db.models import Tenant

    tenant = Tenant(name="TrA", timezone="Asia/Kolkata")
    session.add(tenant)
    await session.flush()
    await session.commit()
    key = await make_api_key(tenant.id)
    version_id = await _seed_version(session, client, key["plaintext"])

    resp = await client.post("/v1/admin/receptionist/test-runs", json={
        "version_id": version_id, "scenario_id": "booking",
    }, headers={"X-Admin-Key": key["plaintext"]})
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "QUEUED"
    assert body["scenario_id"] == "booking"

    runs = (await client.get("/v1/admin/receptionist/test-runs", headers={"X-Admin-Key": key["plaintext"]})).json()["items"]
    assert len(runs) == 1


@pytest.mark.asyncio
async def test_test_run_idempotent(session, client, make_api_key, no_execute):
    from receptionist.infrastructure.db.models import Tenant

    tenant = Tenant(name="TrB", timezone="Asia/Kolkata")
    session.add(tenant)
    await session.flush()
    await session.commit()
    key = await make_api_key(tenant.id)
    version_id = await _seed_version(session, client, key["plaintext"])
    payload = {"version_id": version_id, "scenario_id": "booking", "idempotency_key": "dup-1"}

    first = (await client.post("/v1/admin/receptionist/test-runs", json=payload, headers={"X-Admin-Key": key["plaintext"]})).json()
    second = (await client.post("/v1/admin/receptionist/test-runs", json=payload, headers={"X-Admin-Key": key["plaintext"]})).json()
    assert first["id"] == second["id"]

    runs = (await client.get("/v1/admin/receptionist/test-runs", headers={"X-Admin-Key": key["plaintext"]})).json()["items"]
    assert len(runs) == 1


@pytest.mark.asyncio
async def test_test_run_version_validation(session, client, make_api_key, no_execute):
    from receptionist.infrastructure.db.models import Tenant

    tenant_a = Tenant(name="TrC", timezone="Asia/Kolkata")
    tenant_b = Tenant(name="TrD", timezone="Asia/Kolkata")
    session.add_all([tenant_a, tenant_b])
    await session.flush()
    await session.commit()
    key_a = await make_api_key(tenant_a.id)
    key_b = await make_api_key(tenant_b.id)
    version_id = await _seed_version(session, client, key_a["plaintext"])

    # wrong-tenant version -> 404
    resp = await client.post("/v1/admin/receptionist/test-runs", json={
        "version_id": version_id, "scenario_id": "booking",
    }, headers={"X-Admin-Key": key_b["plaintext"]})
    assert resp.status_code == 404

    # unknown scenario -> 422
    resp = await client.post("/v1/admin/receptionist/test-runs", json={
        "version_id": version_id, "scenario_id": "nonsense",
    }, headers={"X-Admin-Key": key_a["plaintext"]})
    assert resp.status_code == 422


@pytest.mark.asyncio
async def test_test_runs_tenant_scoped(session, client, make_api_key, no_execute):
    from receptionist.infrastructure.db.models import Tenant

    tenant_a = Tenant(name="TrE", timezone="Asia/Kolkata")
    tenant_b = Tenant(name="TrF", timezone="Asia/Kolkata")
    session.add_all([tenant_a, tenant_b])
    await session.flush()
    await session.commit()
    key_a = await make_api_key(tenant_a.id)
    key_b = await make_api_key(tenant_b.id)
    version_id = await _seed_version(session, client, key_a["plaintext"])

    run = (await client.post("/v1/admin/receptionist/test-runs", json={
        "version_id": version_id, "scenario_id": "booking",
    }, headers={"X-Admin-Key": key_a["plaintext"]})).json()

    # Tenant B cannot see or fetch Tenant A's run.
    runs_b = (await client.get("/v1/admin/receptionist/test-runs", headers={"X-Admin-Key": key_b["plaintext"]})).json()["items"]
    assert runs_b == []
    assert (await client.get(f"/v1/admin/receptionist/test-runs/{run['id']}", headers={"X-Admin-Key": key_b["plaintext"]})).status_code == 404


@pytest.mark.asyncio
async def test_state_transitions(session, client, make_api_key, no_execute):
    from receptionist.infrastructure.db.models import Tenant

    tenant = Tenant(name="TrG", timezone="Asia/Kolkata")
    session.add(tenant)
    await session.flush()
    await session.commit()
    key = await make_api_key(tenant.id)
    version_id = await _seed_version(session, client, key["plaintext"])
    run = (await client.post("/v1/admin/receptionist/test-runs", json={
        "version_id": version_id, "scenario_id": "booking",
    }, headers={"X-Admin-Key": key["plaintext"]})).json()

    # Cancel a QUEUED run.
    cancelled = (await client.post(f"/v1/admin/receptionist/test-runs/{run['id']}/cancel", headers={"X-Admin-Key": key["plaintext"]})).json()
    assert cancelled["status"] == "CANCELLED"

    # Cancelling again -> 409 (already terminal).
    again = await client.post(f"/v1/admin/receptionist/test-runs/{run['id']}/cancel", headers={"X-Admin-Key": key["plaintext"]})
    assert again.status_code == 409
