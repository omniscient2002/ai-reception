from typing import Protocol

from receptionist.ports.canonical import ObjectKey


class StorageProvider(Protocol):
    """Object storage (doc §22): recordings/transcripts, KMS-encrypted,
    signed-URL playback, prefix erasure for GDPR/DPDP."""

    async def put(self, key: ObjectKey, data: bytes, *, kms: bool = True) -> None:
        ...

    async def signed_url(self, key: ObjectKey, ttl_seconds: int) -> str:
        ...

    async def delete_prefix(self, bucket: str, prefix: str) -> None:
        ...
