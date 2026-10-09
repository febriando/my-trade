from typing import Optional
import redis.asyncio as aioredis
from app.core.config import settings
from app.core.logging import logger

_redis_client: Optional[aioredis.Redis] = None
_in_memory_cache: dict[str, str] = {}


async def get_redis_client() -> Optional[aioredis.Redis]:
    global _redis_client
    if _redis_client is None:
        try:
            _redis_client = aioredis.from_url(
                settings.REDIS_URL,
                decode_responses=True,
                socket_connect_timeout=2.0,
                socket_timeout=2.0
            )
            # Test connectivity
            await _redis_client.ping()
        except Exception as e:
            logger.warning(f"Redis unavailable at {settings.REDIS_URL}: {e}. Operating with in-memory fallback.")
            _redis_client = None
    return _redis_client


async def close_redis_client() -> None:
    global _redis_client
    if _redis_client:
        await _redis_client.close()
        _redis_client = None


async def check_redis_health() -> bool:
    try:
        client = await get_redis_client()
        if client:
            return bool(await client.ping())
        return False
    except Exception:
        return False


async def set_idempotency_key(key: str, value: str, ttl_seconds: int = 300) -> bool:
    """
    Acquire an idempotent execution slot using SET NX EX.
    Returns True if successfully set (first execution), False if key already exists.
    """
    client = await get_redis_client()
    if client:
        try:
            acquired = await client.set(f"idemp:{key}", value, nx=True, ex=ttl_seconds)
            return bool(acquired)
        except Exception as e:
            logger.error(f"Redis idempotency error for {key}: {e}")
    
    # In-memory fallback
    memory_key = f"idemp:{key}"
    if memory_key in _in_memory_cache:
        return False
    _in_memory_cache[memory_key] = value
    return True


async def get_cached_value(key: str) -> Optional[str]:
    client = await get_redis_client()
    if client:
        try:
            return await client.get(key)
        except Exception:
            pass
    return _in_memory_cache.get(key)


async def set_cached_value(key: str, value: str, ttl_seconds: int = 60) -> None:
    client = await get_redis_client()
    if client:
        try:
            await client.set(key, value, ex=ttl_seconds)
            return
        except Exception:
            pass
    _in_memory_cache[key] = value
