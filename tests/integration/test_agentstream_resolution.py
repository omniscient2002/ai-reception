import uuid

import pytest
from sqlalchemy import delete

from receptionist.api.routes.agentstream import _resolve_phone
from receptionist.infrastructure.db.models import PhoneNumber, Tenant


@pytest.mark.asyncio
async def test_resolve_phone_only_matches_dest_no_fallback(session):
    t1 = Tenant(name="t1", timezone="Asia/Kolkata")
    t2 = Tenant(name="t2", timezone="Asia/Kolkata")
    session.add_all([t1, t2])
    await session.flush()

    num_known = "+919" + str(uuid.uuid4().int % 10**9).zfill(9)
    num_other = "+918" + str(uuid.uuid4().int % 10**9).zfill(9)
    num_unknown = "+911" + str(uuid.uuid4().int % 10**9).zfill(9)
    session.add_all([
        PhoneNumber(tenant_id=t1.id, provider="exotel", number_e164=num_known, status="active"),
        PhoneNumber(tenant_id=t2.id, provider="exotel", number_e164=num_other, status="active"),
    ])
    await session.commit()
    try:
        # An unknown destination must NOT fall back to any active number.
        assert await _resolve_phone(session, num_unknown) is None
        assert await _resolve_phone(session, None) is None
        # A known destination resolves exactly.
        phone = await _resolve_phone(session, num_known)
        assert phone is not None
        assert phone.number_e164 == num_known
    finally:
        await session.execute(delete(PhoneNumber).where(
            PhoneNumber.number_e164.in_([num_known, num_other])))
        await session.execute(delete(Tenant).where(Tenant.id.in_([t1.id, t2.id])))
        await session.commit()