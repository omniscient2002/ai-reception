from dataclasses import dataclass
from typing import Protocol


@dataclass
class ProviderSendResult:
    message_id: str

class MessagingProvider(Protocol):
    async def send_template(
        self,
        *,
        to_e164: str,
        template: str,
        params: list[str],
        idempotency_key: str,
        language: str
    ) -> ProviderSendResult:
        ...
