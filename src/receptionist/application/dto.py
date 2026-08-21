import uuid
from datetime import datetime
from enum import Enum
from typing import Any

from pydantic import BaseModel


class ToolStatus(str, Enum):
    SUCCESS = "success"
    REJECTED = "rejected"
    CONFLICT = "conflict"
    VALIDATION_ERROR = "validation_error"
    UNAVAILABLE = "unavailable"

class ToolResult(BaseModel):
    status: ToolStatus
    data: dict[str, Any] | None = None
    error_code: str | None = None
    caller_message_hint: str | None = None
    alternatives: dict[str, Any] | None = None
    replayed: bool = False

class SlotOffer(BaseModel):
    service_id: uuid.UUID
    service_name: str
    start_utc: datetime
    end_utc: datetime
    doctor_id: uuid.UUID
    doctor_name: str
    hold_token: str
    expires_at: datetime

class SlotSearchResult(BaseModel):
    offers: list[SlotOffer]
    spoken_date_hint: str
    next_available: dict[str, Any] | None = None
    caller_existing_appointments: list[dict[str, Any]] | None = None

class BookingResult(BaseModel):
    status: ToolStatus
    confirmation_code: str | None = None
    alternatives: list[SlotOffer] | None = None
    error_message: str | None = None
    error_code: str | None = None

    @classmethod
    def success(cls, confirmation_code: str) -> "BookingResult":
        return cls(status=ToolStatus.SUCCESS, confirmation_code=confirmation_code)

    @classmethod
    def conflict(cls, alternatives: list[SlotOffer]) -> "BookingResult":
        return cls(status=ToolStatus.CONFLICT, alternatives=alternatives)

class CancelResult(BaseModel):
    status: ToolStatus
    error_message: str | None = None

class RescheduleResult(BaseModel):
    status: ToolStatus
    confirmation_code: str | None = None
    alternatives: list[SlotOffer] | None = None
