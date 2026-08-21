import uuid

import structlog

from receptionist.ports.messaging import ProviderSendResult

logger = structlog.get_logger(__name__)

class MockWhatsAppAdapter:
    async def send_template(
        self,
        *,
        to_e164: str,
        template: str,
        params: list[str],
        idempotency_key: str,
        language: str
    ) -> ProviderSendResult:
        logger.info("mock_whatsapp_send", to=to_e164, template=template, params=params)
        return ProviderSendResult(message_id=f"mock-{uuid.uuid4()}")
