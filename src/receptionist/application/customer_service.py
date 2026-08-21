import uuid
from typing import Any

from receptionist.infrastructure.db.repositories import SqlCustomerRepository


async def get_or_create_customer(*, session: Any, tenant_id: uuid.UUID, phone_e164: str,
                                  full_name: str) -> Any:
    return await SqlCustomerRepository(session).get_or_create(tenant_id, phone_e164, full_name)
