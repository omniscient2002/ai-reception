"""DSR processing worker (doc §29.2): run erasure/export for a submitted
data-subject request, delete recordings via the storage port, and write a
completion receipt. DB anonymization is the committed erasure; recording
deletion is best-effort with prefixes recorded in the receipt for retry."""
import uuid
from typing import Any

from sqlalchemy import select

from receptionist.application import dsr_service
from receptionist.composition import build_storage_provider
from receptionist.config import get_settings
from receptionist.infrastructure.db import engine as db_engine
from receptionist.infrastructure.db.models import DsrRequest, ProcessedEvent
from receptionist.logging import get_logger
from receptionist.ports.canonical import PermanentError

logger = get_logger()


async def process_dsr(ctx: dict[str, Any], payload: dict[str, Any]) -> None:
    tenant_id = payload["tenant_id"]
    data = payload["payload"]
    dedupe_key = payload["dedupe_key"]
    settings = get_settings()

    try:
        request_id = uuid.UUID(str(data.get("dsr_request_id")))
    except (TypeError, ValueError) as exc:
        raise PermanentError("invalid dsr_request_id") from exc

    async with db_engine.async_session_factory() as session:
        if (await session.execute(select(ProcessedEvent).where(
            ProcessedEvent.consumer == "process_dsr", ProcessedEvent.dedupe_key == dedupe_key,
        ))).scalars().first():
            return

        request = await session.get(DsrRequest, request_id)
        if request is None or request.tenant_id != tenant_id:
            raise PermanentError("dsr request not found")
        if request.status != "pending":
            session.add(ProcessedEvent(consumer="process_dsr", dedupe_key=dedupe_key))
            await session.commit()
            return

        try:
            if request.kind == "erasure":
                result = await dsr_service.process_erasure(
                    session, tenant_id=tenant_id,
                    subject_type=request.subject_type, subject_id=request.subject_id,
                )
                storage = build_storage_provider(settings)
                deleted: list[str] = []
                if storage is not None:
                    for prefix in result["prefixes"]:
                        try:
                            await storage.delete_prefix(settings.recordings_bucket or "", prefix)
                            deleted.append(prefix)
                        except Exception as exc:  # best-effort; recorded for retry
                            logger.warning("dsr_recording_delete_failed", prefix=prefix, error=str(exc))
                request.receipt = {
                    "anonymized": result["anonymized"],
                    "recording_prefixes": result["prefixes"],
                    "recordings_deleted": deleted,
                    "completed_at": dsr_service.now_iso(),
                }
            else:
                request.receipt = {
                    "export": await dsr_service.process_export(
                        session, tenant_id=tenant_id,
                        subject_type=request.subject_type, subject_id=request.subject_id,
                    ),
                    "completed_at": dsr_service.now_iso(),
                }
            request.status = "completed"
            from datetime import UTC, datetime

            request.completed_at = datetime.now(UTC)
            session.add(ProcessedEvent(consumer="process_dsr", dedupe_key=dedupe_key))
            await session.commit()
        except Exception as exc:
            await session.rollback()
            async with db_engine.async_session_factory() as s2:
                r2 = await s2.get(DsrRequest, request_id)
                if r2 is not None:
                    r2.status = "failed"
                    r2.error = str(exc)
                await s2.commit()
            raise
