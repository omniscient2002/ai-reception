import pytest


@pytest.mark.asyncio
async def test_workspace_requires_key(client):
    for path in ("/v1/admin/me", "/v1/admin/team", "/v1/admin/receptionist"):
        response = await client.get(path)
        assert response.status_code == 401, path


@pytest.mark.asyncio
async def test_me_returns_role_and_permissions(client, seeded, make_api_key):
    key = await make_api_key(seeded["tenant_id"])
    response = await client.get("/v1/admin/me", headers={"X-Admin-Key": key["plaintext"]})
    assert response.status_code == 200
    body = response.json()
    assert body["role"] == "admin"
    assert "call:read" in body["permissions"]
    assert "billing:write" not in body["permissions"]


@pytest.mark.asyncio
async def test_receptionist_config(client, seeded, make_api_key):
    key = await make_api_key(seeded["tenant_id"])
    response = await client.get("/v1/admin/receptionist", headers={"X-Admin-Key": key["plaintext"]})
    assert response.status_code == 200
    body = response.json()
    assert body["name"] == "Asha"
    assert "en-IN" in body["languages"]
    assert len(body["business_hours"]) == 7
    assert len(body["services"]) >= 1


@pytest.mark.asyncio
async def test_phone_numbers(client, seeded, make_api_key):
    key = await make_api_key(seeded["tenant_id"])
    response = await client.get("/v1/admin/phone-numbers", headers={"X-Admin-Key": key["plaintext"]})
    assert response.status_code == 200
    assert len(response.json()["items"]) >= 1


@pytest.mark.asyncio
async def test_settings(client, seeded, make_api_key):
    key = await make_api_key(seeded["tenant_id"])
    response = await client.get("/v1/admin/settings", headers={"X-Admin-Key": key["plaintext"]})
    assert response.status_code == 200
    body = response.json()
    assert body["business_name"] == "SmileCare Dental — Indiranagar, Bengaluru"
    assert body["currency"] == "INR"


@pytest.mark.asyncio
async def test_billing_and_integrations_shape(client, seeded, make_api_key):
    key = await make_api_key(seeded["tenant_id"])
    billing = await client.get("/v1/admin/billing", headers={"X-Admin-Key": key["plaintext"]})
    assert billing.status_code == 200
    assert "plan" in billing.json()

    integrations = await client.get("/v1/admin/integrations", headers={"X-Admin-Key": key["plaintext"]})
    assert integrations.status_code == 200
    assert "items" in integrations.json()
