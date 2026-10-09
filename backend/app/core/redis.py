import time
from typing import Optional
import redis.asyncio as aioredis
from app.core.config import settings
from app.core.logging import logger

_redis_client: Optional[aioredis.Redis] = None
_redis_last_check_time: float = 0.0
_redis_available: bool = False
_in_memory_cache: dict[str, str] = {}


async def get_redis_client() -> Optional[aioredis.Redis]:
    global _redis_client, _redis_last_check_time, _redis_available
    now = time.time()
    
    if _redis_client is not None and _redis_available:
        return _redis_client
        
    if not _redis_available and (now - _redis_last_check_time < 30.0):
        return None
        
    _redis_last_check_time = now
    try:
        client = aioredis.from_url(
            settings.REDIS_URL,
            decode_responses=True,
            socket_connect_timeout=0.5,
            socket_timeout=0.5
        )
        await client.ping()
        _redis_client = client
        _redis_available = True
        logger.info(f"Connected to Redis at {settings.REDIS_URL}")
        return _redis_client
    except Exception as e:
        if _redis_available or (_redis_last_check_time == now and _redis_client is not None):
            logger.warning(f"Redis unavailable at {settings.REDIS_URL}: {e}. Operating with in-memory fallback.")
        _redis_available = False
        _redis_client = None
        return None


async def close_redis_client() -> None:
    global _redis_client, _redis_available
    if _redis_client:
        await _redis_client.close()
        _redis_client = None
        _redis_available = False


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
