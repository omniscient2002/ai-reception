from typing import Any

from pydantic import BaseModel, ConfigDict


class VapiCallInfo(BaseModel):
    model_config = ConfigDict(extra="allow")
    id: str | None = None
    assistantId: str | None = None
    customer: dict[str, Any] | None = None

class VapiMessage(BaseModel):
    model_config = ConfigDict(extra="allow")
    type: str
    call: VapiCallInfo | None = None
    toolCallList: list[dict[str, Any]] | None = None
    functionCall: dict[str, Any] | None = None
