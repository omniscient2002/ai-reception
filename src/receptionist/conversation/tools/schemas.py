import uuid
from datetime import date, datetime
from typing import Literal

import phonenumbers
from pydantic import BaseModel, ConfigDict, Field, field_validator


class ToolContext(BaseModel):
    model_config = ConfigDict(frozen=True)
    tenant_id: uuid.UUID
    agent_id: uuid.UUID
    business_id: uuid.UUID
    call_id: uuid.UUID
    conversation_id: uuid.UUID
    caller_phone_e164: str | None
    now_utc: datetime

class GetBusinessInfoArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    pass

class GetBusinessHoursArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    day: date | None = None

class CheckAvailabilityArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    service_id: uuid.UUID | None = None
    service_name: str | None = Field(default=None, max_length=100)
    doctor_id: uuid.UUID | None = None
    doctor_name: str | None = Field(default=None, max_length=100)
    preferred_date: date
    time_window: Literal["morning","afternoon","evening","any"] = "any"

class GetServicePriceArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    service_id: uuid.UUID | None = None
    service_name: str | None = Field(default=None, max_length=100)

class BookAppointmentArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    service_id: uuid.UUID
    doctor_id: uuid.UUID
    start_at: datetime
    slot_hold_token: str = Field(max_length=64, description="the hold_token value returned by check_availability for the exact slot the caller chose; never invent this value")
    customer_name: str = Field(min_length=2, max_length=80)
    customer_phone_e164: str | None = Field(default=None, description="only if the caller explicitly provides a different number; otherwise omit")
    notes: str | None = Field(default=None, max_length=500)

    @field_validator("start_at")
    @classmethod
    def require_timezone(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("start_at must include a timezone; copy start_utc exactly from the selected offer")
        return value

class CancelAppointmentArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    appointment_id: uuid.UUID | None = None
    appointment_date: date | None = None
    reason: str | None = Field(default=None, max_length=200)

class RescheduleAppointmentArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    appointment_id: uuid.UUID
    new_start_at: datetime
    slot_hold_token: str = Field(max_length=64, description="the hold_token value returned by check_availability for the exact slot the caller chose; never invent this value")

class SendConfirmationArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    appointment_id: uuid.UUID
    channel: Literal["whatsapp","sms"] = "whatsapp"

class TransferToHumanArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    reason_code: Literal["caller_request","medical_question","angry","repeated_failure","payment_dispute","other"]
    summary: str = Field(max_length=1000)

def normalize_phone(raw: str, default_region: str = "IN") -> str:
    try:
        parsed = phonenumbers.parse(raw, default_region)
        if not phonenumbers.is_valid_number(parsed):
            raise ValueError("Invalid phone number")
        return phonenumbers.format_number(parsed, phonenumbers.PhoneNumberFormat.E164)
    except phonenumbers.NumberParseException as e:
        raise ValueError(f"Invalid phone number format: {e}")
