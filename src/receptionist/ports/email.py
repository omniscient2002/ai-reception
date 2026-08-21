from typing import Protocol

from receptionist.ports.canonical import EmailMessage


class EmailProvider(Protocol):
    """Transactional email (doc §23, SES)."""

    async def send(self, message: EmailMessage) -> str:
        ...
