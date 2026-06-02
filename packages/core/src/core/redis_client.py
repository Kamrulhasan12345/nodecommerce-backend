"""Async Redis client singleton with connection pool."""

from typing import Any

import structlog
from redis.asyncio import ConnectionPool, Redis

from core.config import settings

logger = structlog.get_logger(__name__)

_pool: ConnectionPool | None = None
_redis: Redis | None = None


async def get_redis() -> Redis:
    global _pool, _redis
    if _redis is None:
        _pool = ConnectionPool.from_url(settings.REDIS_URL, max_connections=20)
        _redis = Redis(connection_pool=_pool)
        logger.info("redis.connection_pool_created", url=settings.REDIS_URL)
    return _redis


async def close_redis() -> None:
    global _pool, _redis
    if _redis is not None:
        await _redis.aclose()
        _redis = None
    if _pool is not None:
        await _pool.aclose()
        _pool = None
    logger.info("redis.connection_pool_closed")


async def cache_get(key: str) -> Any | None:
    r = await get_redis()
    value = await r.get(key)
    if value is not None:
        import json
        return json.loads(value)
    return None


async def cache_set(key: str, value: Any, ttl_seconds: int = 3600) -> None:
    r = await get_redis()
    import json
    await r.setex(key, ttl_seconds, json.dumps(value))


async def cache_delete(key: str) -> None:
    r = await get_redis()
    await r.delete(key)


async def cache_delete_pattern(pattern: str) -> int:
    r = await get_redis()
    keys = await r.keys(pattern)
    if keys:
        return await r.delete(*keys)
    return 0
