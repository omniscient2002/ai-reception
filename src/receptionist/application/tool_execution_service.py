import hashlib
import json
import uuid
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select

from receptionist.application.dto import ToolResult
from receptionist.infrastructure.db.models import ToolExecution


class ToolExecutionService:
    @staticmethod
    async def execute(
        uow: Any, tenant_id: uuid.UUID, call_id: uuid.UUID, conversation_id: uuid.UUID,
        tool_name: str, args: dict[str, Any], func: Callable[..., Awaitable[ToolResult]],
        *func_args: Any, **func_kwargs: Any,
    ) -> ToolResult:
        key = hashlib.sha256(
            f"{call_id}:{tool_name}:{json.dumps(args, sort_keys=True, default=str)}".encode()
        ).hexdigest()[:32]
        existing = (await uow.session.execute(select(ToolExecution).where(
            ToolExecution.tenant_id == tenant_id, ToolExecution.idempotency_key == key,
        ))).scalars().first()
        if existing:
            result = ToolResult.model_validate(existing.result or {"status": existing.status})
            result.replayed = True
            return result
        started = datetime.now(UTC)
        result = await func(*func_args, **func_kwargs)
        latency = int((datetime.now(UTC) - started).total_seconds() * 1000)
        uow.session.add(ToolExecution(
            tenant_id=tenant_id, call_id=call_id, conversation_id=conversation_id,
            tool_name=tool_name, args=args, idempotency_key=key,
            status=result.status.value, result=result.model_dump(mode="json"), latency_ms=latency,
        ))
        await uow.session.flush()
        return result
