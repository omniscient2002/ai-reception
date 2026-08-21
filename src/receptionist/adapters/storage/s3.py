"""S3 storage adapter (doc §22): KMS-encrypted recordings, signed URLs,
prefix erasure for GDPR/DPDP. The boto3 client is injected for testability and
created lazily (only when storage is configured) so no AWS SDK is required in
tests or when the feature is off."""
import asyncio
from typing import Any

from receptionist.ports.canonical import ObjectKey


class S3StorageAdapter:
    def __init__(self, *, region: str, bucket: str, client: Any | None = None) -> None:
        self._region = region
        self._bucket = bucket
        self._client = client

    def _get_client(self) -> Any:
        if self._client is None:
            import boto3  # type: ignore[import-not-found]

            self._client = boto3.client("s3", region_name=self._region)
        return self._client

    async def put(self, key: ObjectKey, data: bytes, *, kms: bool = True) -> None:
        client = self._get_client()
        extra: dict[str, Any] = {"ServerSideEncryption": "aws:kms"} if kms else {}
        await asyncio.to_thread(
            client.put_object,
            Bucket=key.bucket or self._bucket, Key=key.key, Body=data, **extra,
        )

    async def signed_url(self, key: ObjectKey, ttl_seconds: int) -> str:
        client = self._get_client()
        return await asyncio.to_thread(
            client.generate_presigned_url,
            "get_object",
            Params={"Bucket": key.bucket or self._bucket, "Key": key.key},
            ExpiresIn=ttl_seconds,
        )

    async def delete_prefix(self, bucket: str, prefix: str) -> None:
        client = self._get_client()
        target = bucket or self._bucket

        def _collect() -> list[str]:
            keys: list[str] = []
            paginator = client.get_paginator("list_objects_v2")
            for page in paginator.paginate(Bucket=target, Prefix=prefix):
                for obj in page.get("Contents", []):
                    keys.append(obj["Key"])
            return keys

        keys = await asyncio.to_thread(_collect)
        if not keys:
            return
        await asyncio.to_thread(
            client.delete_objects,
            Bucket=target,
            Delete={"Objects": [{"Key": k} for k in keys]},
        )
