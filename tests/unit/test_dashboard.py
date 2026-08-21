import pytest


@pytest.mark.asyncio
async def test_dashboard_serves_index(client):
    response = await client.get("/")
    assert response.status_code == 200
    assert "Receptionist" in response.text
    assert "dashboard" in response.text.lower()


@pytest.mark.asyncio
async def test_dashboard_serves_static_assets(client):
    for path in ("/static/app.js", "/static/style.css"):
        response = await client.get(path)
        assert response.status_code == 200
