import asyncio
import sys
from datetime import UTC, datetime

import httpx
from sqlalchemy import select

from receptionist.config import get_settings
from receptionist.conversation.policy import compile_assistant
from receptionist.infrastructure.db.engine import async_session_factory
from receptionist.infrastructure.db.models import (
    Agent,
    Business,
    BusinessHour,
    Doctor,
    Holiday,
    PhoneNumber,
    Service,
    Tenant,
)


async def provision(update: bool = False) -> None:
    settings = get_settings()
    if not settings.vapi_api_key:
        print("Missing VAPI_API_KEY in settings.")
        sys.exit(1)
        
    public_url = getattr(settings, 'public_base_url', None)
    if not public_url:
        print("Missing PUBLIC_BASE_URL in settings (.env). Please run ngrok and add it.")
        sys.exit(1)

    async with async_session_factory() as session:
        # Get all required data (assuming a single seeded tenant for the MVP)
        tenant = (await session.execute(select(Tenant))).scalars().first()
        if not tenant:
            print("No tenant found. Did you run the seed script?")
            sys.exit(1)

        business = (await session.execute(select(Business).where(Business.tenant_id == tenant.id))).scalars().first()
        agent = (await session.execute(select(Agent).where(Agent.tenant_id == tenant.id))).scalars().first()
        services = list((await session.execute(select(Service).where(Service.tenant_id == tenant.id))).scalars().all())
        doctors = list((await session.execute(select(Doctor).where(Doctor.tenant_id == tenant.id))).scalars().all())
        hours = list((await session.execute(select(BusinessHour).where(BusinessHour.tenant_id == tenant.id))).scalars().all())
        holidays = list((await session.execute(select(Holiday).where(Holiday.tenant_id == tenant.id))).scalars().all())
        
        phone_number = (await session.execute(
            select(PhoneNumber).where(PhoneNumber.tenant_id == tenant.id, PhoneNumber.provider == 'vapi')
        )).scalars().first()
        
        if not business or not agent:
            print("Missing business or agent data. Did you run the seed script?")
            sys.exit(1)

        compiled = compile_assistant(
            tenant=tenant,
            business=business,
            agent=agent,
            services=services,
            doctors=doctors,
            hours=hours,
            holidays=holidays,
            now_utc=datetime.now(UTC)
        )
        
        # Inject server configuration for webhooks
        compiled["serverMessages"] = ["status-update", "end-of-call-report", "tool-calls", "transcript"]
        compiled["server"] = {
            "url": f"{public_url.rstrip('/')}/webhooks/vapi",
            "headers": {
                "Authorization": f"Bearer {settings.vapi_webhook_secret.get_secret_value()}"
            }
        }
        
        headers = {
            "Authorization": f"Bearer {settings.vapi_api_key.get_secret_value()}",
            "Content-Type": "application/json"
        }
        
        assistant_id = phone_number.voice_assistant_ref if phone_number else None
        
        async with httpx.AsyncClient(timeout=60.0) as client:
            if assistant_id and update:
                print(f"Updating existing assistant {assistant_id}...")
                resp = await client.patch(f"{settings.vapi_base_url}/assistant/{assistant_id}", json=compiled, headers=headers)
                if resp.status_code != 200:
                    print(f"Failed to update: {resp.text}")
                    resp.raise_for_status()
                print("Updated successfully!")
            else:
                print("Creating new assistant...")
                resp = await client.post(f"{settings.vapi_base_url}/assistant", json=compiled, headers=headers)
                if resp.status_code != 201 and resp.status_code != 200:
                    print(f"Failed to create: {resp.text}")
                    resp.raise_for_status()
                
                data = resp.json()
                assistant_id = data.get("id")
                print(f"Created assistant! ID: {assistant_id}")
                
                if phone_number:
                    phone_number.voice_assistant_ref = assistant_id
                    await session.commit()
                    print(f"Saved assistant ID to phone_number {phone_number.number_e164} in database.")
                else:
                    print("Warning: No Vapi phone number found in DB to attach the assistant_id to.")

if __name__ == "__main__":
    is_update = "--update" in sys.argv
    asyncio.run(provision(update=is_update))
