import pytest
from httpx import ASGITransport, AsyncClient

from receptionist.api.main import create_app
from receptionist.logging import _redact_dict


@pytest.fixture
def app():
    return create_app()

@pytest.fixture
async def client(app):
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        yield c

@pytest.mark.asyncio
async def test_live_returns_200(client: AsyncClient):
    response = await client.get("/health/live")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}

@pytest.mark.asyncio
async def test_ready_503_when_db_down(client: AsyncClient, monkeypatch):
    from receptionist.api.routes import health
    
    class FakeSession:
        async def __aenter__(self): return self
        async def __aexit__(self, exc_type, exc, tb): pass
        async def execute(self, *args, **kwargs):
            raise Exception("DB Down")
            
    def fake_factory():
        return FakeSession()
        
    monkeypatch.setattr(health, "async_session_factory", fake_factory)
    
    response = await client.get("/health/ready")
    assert response.status_code == 503
    assert response.json()["postgres"] == "error"

@pytest.mark.asyncio
async def test_problem_json_shape(client: AsyncClient):
    response = await client.get("/does/not/exist")
    assert response.status_code == 404
    data = response.json()
    assert "type" in data
    assert "title" in data
    assert "status" in data
    assert "code" in data
    assert "trace_id" in data
    assert data["status"] == 404
    assert response.headers["Content-Type"] == "application/problem+json"

def test_redaction():
    log_event = {
        "api_key": "xyz123",
        "phone": "+919876543210",
        "caller_phone_masked": "+919876543210",
        "nested": {
            "password": "secret_password",
            "normal": "value"
        }
    }
    redacted = _redact_dict(log_event)
    assert redacted["api_key"] == "***"
    assert redacted["phone"] == "***3210"
    assert redacted["caller_phone_masked"] == "+919876543210"
    assert redacted["nested"]["password"] == "***"
    assert redacted["nested"]["normal"] == "value"
