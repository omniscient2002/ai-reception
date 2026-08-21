from typing import Any

import redis.asyncio as redis


class RedisClient:
    def __init__(self, client: "redis.Redis[Any]") -> None:
        self._client = client

    @classmethod
    def from_url(cls, url: str) -> "RedisClient":
        client = redis.Redis.from_url(url, decode_responses=True)
        return cls(client)

    async def ping(self) -> bool:
        return await self._client.ping()

    async def set_hold(self, key: str, token: str, ttl_seconds: int) -> bool:
        return bool(await self._client.set(key, token, ex=ttl_seconds, nx=True))

    async def refresh_hold(self, key: str, ttl_seconds: int) -> bool:
        return bool(await self._client.expire(key, ttl_seconds))

    async def get(self, key: str) -> str | None:
        return await self._client.get(key)

    async def delete(self, key: str) -> int:
        return int(await self._client.delete(key))

    async def increment(self, key: str) -> int:
        return int(await self._client.incr(key))

    async def expire(self, key: str, ttl_seconds: int) -> bool:
        return bool(await self._client.expire(key, ttl_seconds))

    async def close(self) -> None:
        await self._client.aclose()  # type: ignore[attr-defined]
