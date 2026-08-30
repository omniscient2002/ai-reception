import asyncio
import sys
from datetime import date, time

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert

from receptionist.application.api_key_service import create_api_key, hash_key
from receptionist.config import get_settings
from receptionist.infrastructure.db.engine import async_session_factory
from receptionist.infrastructure.db.models import (
    Agent,
    ApiKey,
    Business,
    BusinessHour,
    Doctor,
    Holiday,
    PhoneNumber,
    Service,
    Tenant,
)


async def seed():
    async with async_session_factory() as session:
        # Upsert Tenant
        # Note: Since id is generated, upsert by natural key isn't directly possible if we don't have a unique constraint on name.
        # We will SELECT first, if not exists, INSERT.
        result = await session.execute(select(Tenant).where(Tenant.name == "SmileCare Dental"))
        tenant = result.scalars().first()
        if not tenant:
            tenant = Tenant(name="SmileCare Dental", timezone="Asia/Kolkata")
            session.add(tenant)
            await session.flush()
        tenant_id = tenant.id

        # Business
        result = await session.execute(select(Business).where(Business.tenant_id == tenant_id, Business.name == "SmileCare Dental — Indiranagar, Bengaluru"))
        business = result.scalars().first()
        if not business:
            business = Business(tenant_id=tenant_id, name="SmileCare Dental — Indiranagar, Bengaluru")
            session.add(business)
            await session.flush()
        business_id = business.id

        # Agent
        result = await session.execute(select(Agent).where(Agent.tenant_id == tenant_id, Agent.name == "Asha"))
        agent = result.scalars().first()
        if not agent:
            agent = Agent(
                tenant_id=tenant_id,
                business_id=business_id,
                name="Asha",
                persona="warm, concise receptionist at a dental clinic",
                languages=["en-IN", "hi"],
                handoff_number_e164="+919800000001"
            )
            session.add(agent)
            await session.flush()
        agent_id = agent.id

        # Phone Number
        stmt = insert(PhoneNumber).values(
            tenant_id=tenant_id,
            business_id=business_id,
            provider="vapi",
            number_e164="+14423639240"
        ).on_conflict_do_update(
            index_elements=["provider", "number_e164"],
            set_={"business_id": business_id}
        ).returning(PhoneNumber.id)
        result = await session.execute(stmt)

        # Exotel AgentStream numbers (local trunk format 04048956896). The trial
        # ExoPhone can rotate; seed each active number to the same tenant/business.
        for number_e164 in ("+914048956896", "+914048217451"):
            await session.execute(
                insert(PhoneNumber).values(
                    tenant_id=tenant_id,
                    business_id=business_id,
                    provider="exotel",
                    number_e164=number_e164
                ).on_conflict_do_update(
                    index_elements=["provider", "number_e164"],
                    set_={"business_id": business_id}
                )
            )

        # Doctors
        doctors = [
            {"full_name": "Dr. Mehta", "specialty": "Endodontist"},
            {"full_name": "Dr. Rao", "specialty": "General Dentist"}
        ]
        doctor_ids = []
        for d in doctors:
            res = await session.execute(select(Doctor).where(Doctor.tenant_id == tenant_id, Doctor.full_name == d["full_name"]))
            doc = res.scalars().first()
            if not doc:
                doc = Doctor(tenant_id=tenant_id, business_id=business_id, full_name=d["full_name"], specialty=d["specialty"])
                session.add(doc)
                await session.flush()
            doctor_ids.append(doc.id)

        # Services
        services = [
            {"name": "Dental Cleaning", "duration": 30, "buffer": 10, "price": 80000},
            {"name": "Root Canal Consultation", "duration": 45, "buffer": 15, "price": 150000},
            {"name": "Tooth Extraction", "duration": 60, "buffer": 15, "price": 250000},
            {"name": "General Checkup", "duration": 20, "buffer": 5, "price": 50000},
        ]
        for s in services:
            stmt = insert(Service).values(
                tenant_id=tenant_id,
                name=s["name"],
                duration_min=s["duration"],
                buffer_after_min=s["buffer"],
                price_paise=s["price"]
            ).on_conflict_do_update(
                index_elements=["tenant_id", "name"],
                set_={"duration_min": s["duration"], "price_paise": s["price"]}
            )
            await session.execute(stmt)

        # Business Hours
        for doc_id in doctor_ids:
            for wd in range(6):  # Mon-Sat (0-5)
                for start, end in [(time(10, 0), time(13, 30)), (time(15, 0), time(19, 0))]:
                    res = await session.execute(
                        select(BusinessHour).where(
                            BusinessHour.tenant_id == tenant_id,
                            BusinessHour.doctor_id == doc_id,
                            BusinessHour.weekday == wd,
                            BusinessHour.start_time == start
                        )
                    )
                    if not res.scalars().first():
                        session.add(BusinessHour(
                            tenant_id=tenant_id, business_id=business_id, doctor_id=doc_id,
                            weekday=wd, start_time=start, end_time=end, kind="work"
                        ))

        # Holidays
        holidays = [
            (date(2025, 10, 20), "Diwali"),
            (date(2026, 1, 26), "Republic Day")
        ]
        for dt, name in holidays:
            res = await session.execute(
                select(Holiday).where(Holiday.tenant_id == tenant_id, Holiday.date == dt)
            )
            if not res.scalars().first():
                session.add(Holiday(tenant_id=tenant_id, business_id=business_id, date=dt, name=name))

        # API key for the admin API (hashed at rest; tenant-scoped).
        seed_key = get_settings().admin_api_seed_key
        if seed_key:
            existing = (await session.execute(select(ApiKey).where(ApiKey.key_hash == hash_key(seed_key)))).scalars().first()
            if not existing:
                await create_api_key(session, tenant_id=tenant_id, name="demo-admin", plaintext=seed_key)
                print(f"Admin API key seeded from ADMIN_API_SEED_KEY: {seed_key}")
            else:
                print("Admin API key already present (from ADMIN_API_SEED_KEY)")
        else:
            if not (await session.execute(select(ApiKey).where(ApiKey.tenant_id == tenant_id))).scalars().first():
                _, plaintext = await create_api_key(session, tenant_id=tenant_id, name="demo-admin")
                print(f"Admin API key (shown once): {plaintext}")
            else:
                print("Admin API key already present for tenant")

        await session.commit()

        print("SEED COMPLETE")
        print(f"Tenant ID: {tenant_id}")
        print(f"Business ID: {business_id}")
        print(f"Agent ID: {agent_id}")
        for doc_id in doctor_ids:
            print(f"Doctor ID: {doc_id}")

if __name__ == "__main__":
    if "--reset-appointments" in sys.argv:
        # TODO: delete appointments, calls, outbox
        pass
    elif "--set-number" in sys.argv:
        pass
    else:
        asyncio.run(seed())
