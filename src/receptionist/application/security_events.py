import uuid
from typing import Any

from receptionist import telemetry
from receptionist.infrastructure.db.models import SecurityEvent


def record_security_event(
    session: Any,
    *,
    kind: str,
    tenant_id: uuid.UUID | None = None,
    actor: str | None = None,
    source_ip: str | None = None,
    detail: dict[str, Any] | None = None,
) -> None:
    session.add(SecurityEvent(
        tenant_id=tenant_id, kind=kind, actor=actor, source_ip=source_ip,
        detail=detail or {},
    ))
    telemetry.security_events_total.add(1, {"kind": kind})
