from dataclasses import dataclass
from typing import Any

from pydantic import BaseModel

from receptionist.conversation.tools.schemas import (
    BookAppointmentArgs,
    CancelAppointmentArgs,
    CheckAvailabilityArgs,
    GetBusinessHoursArgs,
    GetBusinessInfoArgs,
    GetServicePriceArgs,
    RescheduleAppointmentArgs,
    SendConfirmationArgs,
    TransferToHumanArgs,
)


@dataclass(frozen=True)
class ToolDef:
    name: str
    description: str
    args_model: type[BaseModel]
    json_schema: dict[str, Any]
    state_changing: bool
    handler: str
    per_call_limit: int

def make_schema(model: type[BaseModel]) -> dict[str, Any]:
    schema = model.model_json_schema()

    # Vapi/OpenAI/Gemini function schemas strictly forbid "title", choke on
    # "anyOf", and reject "additionalProperties" (Pydantic emits it from
    # extra="forbid"). Strip all three; also inline any "$defs"/"$ref".
    def clean_schema(d: dict[str, Any]) -> None:
        if "title" in d:
            del d["title"]

        if "additionalProperties" in d:
            del d["additionalProperties"]

        if "anyOf" in d:
            types = []
            for item in d["anyOf"]:
                if isinstance(item, dict) and "type" in item:
                    types.append(item["type"])
            if types:
                non_null = [t for t in types if t != "null"]
                d["type"] = non_null[0] if non_null else "string"
            del d["anyOf"]

        for key, value in list(d.items()):
            if isinstance(value, dict):
                clean_schema(value)
            elif isinstance(value, list):
                for item in value:
                    if isinstance(item, dict):
                        clean_schema(item)

    clean_schema(schema)
    return schema

TOOLS = [
    ToolDef(
        name="get_business_hours",
        description="Returns clinic opening hours.",
        args_model=GetBusinessHoursArgs,
        json_schema=make_schema(GetBusinessHoursArgs),
        state_changing=False,
        handler="receptionist.conversation.tools.router.handle_get_business_hours",
        per_call_limit=5
    ),
    ToolDef(
        name="get_business_info",
        description="Returns general clinic information like address.",
        args_model=GetBusinessInfoArgs,
        json_schema=make_schema(GetBusinessInfoArgs),
        state_changing=False,
        handler="receptionist.conversation.tools.router.handle_get_business_info",
        per_call_limit=10
    ),
    ToolDef(
        name="get_service_price",
        description="Returns the price and duration of a clinic service.",
        args_model=GetServicePriceArgs,
        json_schema=make_schema(GetServicePriceArgs),
        state_changing=False,
        handler="receptionist.conversation.tools.router.handle_get_service_price",
        per_call_limit=10
    ),
    ToolDef(
        name="check_availability",
        description="Checks available slots for a specific date and time window. Use to propose times to the caller.",
        args_model=CheckAvailabilityArgs,
        json_schema=make_schema(CheckAvailabilityArgs),
        state_changing=False,
        handler="receptionist.conversation.tools.router.handle_check_availability",
        per_call_limit=15
    ),
    ToolDef(
        name="book_appointment",
        description="Books the exact slot the caller already confirmed aloud. Call ONLY after the caller has clearly said yes to a specific offered date/time. Copy service_id, doctor_id, start_at (the offer's start_utc) and slot_hold_token exactly from the chosen check_availability offer.",
        args_model=BookAppointmentArgs,
        json_schema=make_schema(BookAppointmentArgs),
        state_changing=True,
        handler="receptionist.conversation.tools.router.handle_book_appointment",
        per_call_limit=3
    ),
    ToolDef(
        name="cancel_appointment",
        description="Cancels an appointment.",
        args_model=CancelAppointmentArgs,
        json_schema=make_schema(CancelAppointmentArgs),
        state_changing=True,
        handler="receptionist.conversation.tools.router.handle_cancel_appointment",
        per_call_limit=3
    ),
    ToolDef(
        name="reschedule_appointment",
        description="Reschedules an existing appointment after a new slot is selected.",
        args_model=RescheduleAppointmentArgs,
        json_schema=make_schema(RescheduleAppointmentArgs),
        state_changing=True,
        handler="receptionist.conversation.tools.router.handle_reschedule_appointment",
        per_call_limit=3
    ),
    ToolDef(
        name="send_confirmation",
        description="Queues an appointment confirmation message.",
        args_model=SendConfirmationArgs,
        json_schema=make_schema(SendConfirmationArgs),
        state_changing=True,
        handler="receptionist.conversation.tools.router.handle_send_confirmation",
        per_call_limit=3
    ),
    ToolDef(
        name="transfer_to_human",
        description="Transfers the call to a human clinic staff member.",
        args_model=TransferToHumanArgs,
        json_schema=make_schema(TransferToHumanArgs),
        state_changing=True,
        handler="receptionist.conversation.tools.router.handle_transfer_to_human",
        per_call_limit=3
    ),
]


def per_call_limit(tool_name: str) -> int | None:
    """Per-call invocation cap for a tool, or None if the tool is unknown."""
    for tool in TOOLS:
        if tool.name == tool_name:
            return tool.per_call_limit
    return None
