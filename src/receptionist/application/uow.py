import uuid
from typing import Any

from sqlalchemy import event, text
from sqlalchemy.ext.asyncio import AsyncSession


class UnitOfWork:
    """Async transaction scope.

    When constructed with a tenant_id, the Postgres row-level-security GUC
    (app.tenant_id) is set as the first statement of the transaction, so every
    statement inside the unit is confined to that tenant by the database
    itself. The GUC is re-applied on every transaction begin (including
    autobegin after a rollback), so mid-unit rollbacks cannot silently drop
    the confinement. Without a tenant_id the session runs unrestricted (owner
    role), which is reserved for trusted internal paths: migrations, outbox
    dispatcher, workers, and pre-resolution tenant lookups.
    """

    def __init__(self, session_factory: Any, tenant_id: uuid.UUID | None = None) -> None:
        self._session_factory = session_factory
        self._tenant_id = tenant_id
        self._session: AsyncSession | None = None

    @property
    def session(self) -> AsyncSession:
        if self._session is None:
            raise RuntimeError("Session not started")
        return self._session

    async def __aenter__(self) -> "UnitOfWork":
        session = self._session_factory()
        self._session = session
        if self._tenant_id is not None:
            tenant_id = self._tenant_id

            def _apply_tenant_guc(session_obj: Any, transaction: Any, connection: Any) -> None:
                connection.execute(
                    text("SELECT set_config('app.tenant_id', :t, true)"),
                    {"t": str(tenant_id)},
                )

            event.listen(session.sync_session, "after_begin", _apply_tenant_guc)
        await session.begin()
        return self

    async def __aexit__(self, exc_type: Any, exc_val: Any, exc_tb: Any) -> None:
        session = self._session
        if session is None:
            return
        try:
            if exc_type is not None:
                await session.rollback()
            else:
                await session.commit()
        finally:
            await session.close()

    async def set_tenant(self, tenant_id: uuid.UUID) -> None:
        if self._session is None:
            raise RuntimeError("Session not started")
        self._tenant_id = tenant_id
        await self._session.execute(
            text("SELECT set_config('app.tenant_id', :t, true)"),
            {"t": str(tenant_id)}
        )
