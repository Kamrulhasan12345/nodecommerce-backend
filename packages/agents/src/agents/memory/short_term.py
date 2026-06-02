"""Short-term memory (STM) — Redis session buffer for agent runs."""

from typing import Any

import structlog
from core.redis_client import get_redis

from agents.config import agent_settings

logger = structlog.get_logger(__name__)

PREFIX = "agent:stm:"


async def stm_set(run_id: str, key: str, value: Any) -> None:
    """Store a value in the agent's short-term memory."""
    r = await get_redis()
    await r.hset(f"{PREFIX}{run_id}", key, str(value))
    await r.expire(f"{PREFIX}{run_id}", agent_settings.CENTRAL_AGENT_STM_TTL)
    logger.debug("STM set", run_id=run_id, key=key)


async def stm_get(run_id: str, key: str) -> Any | None:
    """Retrieve a value from STM."""
    r = await get_redis()
    value = await r.hget(f"{PREFIX}{run_id}", key)
    return value.decode() if value else None


async def stm_get_all(run_id: str) -> dict[str, str]:
    """Retrieve all STM data for a run."""
    r = await get_redis()
    data = await r.hgetall(f"{PREFIX}{run_id}")
    return {k.decode(): v.decode() for k, v in data.items()}


async def stm_push(run_id: str, list_key: str, value: Any) -> None:
    """Push a value to a list in STM."""
    r = await get_redis()
    full_key = f"{PREFIX}{run_id}:{list_key}"
    await r.rpush(full_key, str(value))
    await r.expire(full_key, agent_settings.CENTRAL_AGENT_STM_TTL)


async def stm_pop_all(run_id: str, list_key: str) -> list[str]:
    """Pop all values from a list in STM."""
    r = await get_redis()
    full_key = f"{PREFIX}{run_id}:{list_key}"
    values = await r.lrange(full_key, 0, -1)
    await r.delete(full_key)
    return [v.decode() for v in values]


async def stm_clear(run_id: str) -> None:
    """Clear all STM data for a run."""
    r = await get_redis()
    keys = await r.keys(f"{PREFIX}{run_id}*")
    if keys:
        await r.delete(*keys)
    logger.debug("STM cleared", run_id=run_id)
