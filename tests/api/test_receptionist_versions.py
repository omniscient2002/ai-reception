import pytest

from receptionist.infrastructure.db.models import Tenant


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


async def _make_tenant(session, label):
    tenant = Tenant(name=label, timezone="Asia/Kolkata")
    session.add(tenant)
    await session.flush()
    await session.commit()
    return tenant.id


@pytest.mark.asyncio
async def test_versions_require_key(client):
    for path in ("/v1/admin/receptionist/versions", "/v1/admin/receptionist/publish"):
        response = await client.get(path) if "versions" in path and "rollback" not in path else await client.post(path)
        assert response.status_code == 401, path


@pytest.mark.asyncio
async def test_draft_publish_rollback_flow(session, client, make_api_key):
    tenant_id = await _make_tenant(session, "RvA")
    key = await make_api_key(tenant_id)
    h = {"X-Admin-Key": key["plaintext"]}

    # publish without a draft -> 422
    resp = await client.post("/v1/admin/receptionist/publish", headers=h)
    assert resp.status_code == 422

    # save draft v1, publish
    await client.put("/v1/admin/receptionist/draft", json={"config": _config("Asha")}, headers=h)
    pub1 = (await client.post("/v1/admin/receptionist/publish", headers=h)).json()
    assert pub1["status"] == "PUBLISHED"
    assert pub1["config"]["name"] == "Asha"

    # save draft v2, publish (v1 should become ARCHIVED)
    await client.put("/v1/admin/receptionist/draft", json={"config": _config("Meera")}, headers=h)
    pub2 = (await client.post("/v1/admin/receptionist/publish", headers=h)).json()
    assert pub2["config"]["name"] == "Meera"

    versions = (await client.get("/v1/admin/receptionist/versions", headers=h)).json()["items"]
    statuses = {v["status"] for v in versions}
    assert statuses == {"PUBLISHED", "ARCHIVED", "DRAFT"}

    # rollback to v1 (the ARCHIVED Asha version)
    archived = next(v for v in versions if v["config"]["name"] == "Asha" and v["status"] == "ARCHIVED")
    restored = (await client.post(
        f"/v1/admin/receptionist/versions/{archived['id']}/rollback", headers=h,
    )).json()
    assert restored["status"] == "PUBLISHED"
    assert restored["config"]["name"] == "Asha"

    # live published version is now Asha
    live = next(
        v for v in (await client.get("/v1/admin/receptionist/versions", headers=h)).json()["items"]
        if v["status"] == "PUBLISHED"
    )
    assert live["config"]["name"] == "Asha"


@pytest.mark.asyncio
async def test_versions_tenant_scoped(session, client, make_api_key):
    tenant_a = await _make_tenant(session, "RvA")
    tenant_b = await _make_tenant(session, "RvB")
    key_a = await make_api_key(tenant_a)
    key_b = await make_api_key(tenant_b)

    await client.put("/v1/admin/receptionist/draft", json={"config": _config("TenantA")}, headers={"X-Admin-Key": key_a["plaintext"]})
    await client.post("/v1/admin/receptionist/publish", headers={"X-Admin-Key": key_a["plaintext"]})

    versions_b = (await client.get("/v1/admin/receptionist/versions", headers={"X-Admin-Key": key_b["plaintext"]})).json()["items"]
    assert versions_b == []


@pytest.mark.asyncio
async def test_draft_rejects_invalid_config(session, client, make_api_key):
    tenant_id = await _make_tenant(session, "RvC")
    key = await make_api_key(tenant_id)
    resp = await client.put(
        "/v1/admin/receptionist/draft", json={"config": {"name": "No Hours"}},
        headers={"X-Admin-Key": key["plaintext"]},
    )
    assert resp.status_code == 422
