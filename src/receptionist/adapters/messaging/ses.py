"""SES email adapter (doc §23). Injected client, lazy boto3 like the S3 adapter."""
import asyncio
from typing import Any

from receptionist.ports.canonical import EmailMessage


class SESEmailAdapter:
    def __init__(self, *, region: str, from_email: str, client: Any | None = None) -> None:
        self._region = region
        self._from_email = from_email
        self._client = client

    def _get_client(self) -> Any:
        if self._client is None:
            import boto3  # type: ignore[import-not-found]

            self._client = boto3.client("sesv2", region_name=self._region)
        return self._client

    async def send(self, message: EmailMessage) -> str:
        client = self._get_client()
        body: dict[str, Any] = {"Text": {"Data": message.body_text}}
        if message.body_html:
            body["Html"] = {"Data": message.body_html}
        result = await asyncio.to_thread(
            client.send_email,
            FromEmailAddress=self._from_email,
            Destination={"ToAddresses": [message.to]},
            Content={"Simple": {"Subject": {"Data": message.subject}, "Body": body}},
        )
        return str(result.get("MessageId", ""))
