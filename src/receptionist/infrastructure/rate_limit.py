import time

from receptionist.infrastructure.redis_client import RedisClient


class RateLimiter:
    """Fixed-window counter rate limiter on Redis.

    One key per (scope, identity, window); INCR is atomic so concurrent
    requests cannot exceed the limit by more than the race-free count.
    """

    def __init__(self, redis: RedisClient) -> None:
        self._redis = redis

    async def allow(self, scope: str, identity: str, limit: int, window_seconds: int = 60) -> bool:
        bucket = int(time.time() // window_seconds)
        key = f"ratelimit:{scope}:{bucket}:{identity}"
        count = await self._redis.increment(key)
        if count == 1:
            await self._redis.expire(key, window_seconds + 1)
        return count <= limit
