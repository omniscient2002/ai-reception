import httpx

from receptionist.ports.canonical import (
    PermanentError,
    RetryableError,
)
from receptionist.ports.messaging import ProviderSendResult


class WhatsAppCloudAdapter:
    def __init__(self, token: str, phone_number_id: str):
        self.token = token
        self.phone_number_id = phone_number_id
        self.base_url = f"https://graph.facebook.com/v21.0/{phone_number_id}/messages"

    async def send_template(
        self,
        *,
        to_e164: str,
        template: str,
        params: list[str],
        idempotency_key: str,
        language: str
    ) -> ProviderSendResult:
        headers = {
            "Authorization": f"Bearer {self.token}",
            "Content-Type": "application/json"
        }
        
        components = []
        if params:
            components.append({
                "type": "body",
                "parameters": [{"type": "text", "text": p} for p in params]
            })
            
        payload = {
            "messaging_product": "whatsapp",
            "to": to_e164.lstrip("+"),
            "type": "template",
            "template": {
                "name": template,
                "language": {"code": language},
                "components": components
            }
        }

        async with httpx.AsyncClient() as client:
            try:
                response = await client.post(self.base_url, json=payload, headers=headers, timeout=30.0)
            except httpx.RequestError as e:
                raise RetryableError(f"Network error: {e}")

            if response.status_code >= 200 and response.status_code < 300:
                data = response.json()
                msg_id = data.get("messages", [{}])[0].get("id", "unknown")
                return ProviderSendResult(message_id=msg_id)
            elif response.status_code in (429, 500, 502, 503, 504):
                raise RetryableError(f"WhatsApp API error: {response.status_code}")
            else:
                raise PermanentError(f"WhatsApp API permanent error: {response.status_code} {response.text}")
