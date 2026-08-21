import uuid
from datetime import UTC, datetime, timedelta

import pytest

from receptionist.config import get_settings


def _headers() -> dict[str, str]:
    secret = get_settings().vapi_webhook_secret.get_secret_value()
    return {"Authorization": f"Bearer {secret}"}


def _tomorrow_iso() -> str:
    return (datetime.now(UTC) + timedelta(days=1)).date().isoformat()


@pytest.mark.asyncio
async def test_check_availability_resolves_doctor_by_name(client, seeded):
    call_id = f"doctor-name-{uuid.uuid4().hex[:8]}"
    payload = {
        "message": {
            "type": "tool-calls",
            "call": {"id": call_id, "phoneNumber": {"number": "+14423639240"},
                     "customer": {"number": "+919000000001"}},
            "toolCallList": [{
                "id": "tc1", "name": "check_availability",
                "arguments": {
                    "service_name": "Dental Cleaning",
                    "doctor_name": "Rao",
                    "preferred_date": _tomorrow_iso(),
                    "time_window": "any",
                },
            }],
        }
    }
    response = await client.post("/webhooks/vapi", headers=_headers(), json=payload)
    assert response.status_code == 200
    result = response.json()["results"][0]["result"]
    assert result["status"] == "success"
    offers = result["data"]["offers"]
    assert offers and all(o["doctor_name"] == "Dr. Rao" for o in offers)


@pytest.mark.asyncio
async def test_check_availability_unknown_doctor_rejected(client, seeded):
    call_id = f"doctor-name-{uuid.uuid4().hex[:8]}"
    payload = {
        "message": {
            "type": "tool-calls",
            "call": {"id": call_id, "phoneNumber": {"number": "+14423639240"},
                     "customer": {"number": "+919000000002"}},
            "toolCallList": [{
                "id": "tc1", "name": "check_availability",
                "arguments": {
                    "service_name": "Dental Cleaning",
                    "doctor_name": "NonexistentDoctor",
                    "preferred_date": _tomorrow_iso(),
                    "time_window": "any",
                },
            }],
        }
    }
    response = await client.post("/webhooks/vapi", headers=_headers(), json=payload)
    assert response.status_code == 200
    result = response.json()["results"][0]["result"]
    assert result["status"] == "rejected"
    assert result["error_code"] == "DOCTOR_NOT_FOUND"
