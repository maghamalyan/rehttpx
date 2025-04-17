"""
Cache backend module for rehttpx.

This module provides cache backend implementations for storing HTTP responses.
It defines a protocol interface that all cache backends must implement and
provides concrete implementations for memory and Redis.

Usage:
    # Using the memory cache backend
    from rehttpx.cache.backend import MemoryCacheBackend
    from rehttpx.cache import MemoryCacheBackendConfig

    memory_config = MemoryCacheBackendConfig(max_size=100)
    cache_backend = MemoryCacheBackend(memory_config)

    # Using the Redis cache backend
    from rehttpx.cache.backend import RedisCacheBackend
    from rehttpx.cache import RedisCacheBackendConfig, RedisConnectionConfig

    # Option 1: Using connection config
    conn_config = RedisConnectionConfig(
        host="localhost",
        port=6379,
    )
    redis_config = RedisCacheBackendConfig(
        connection=conn_config,
        key_prefix="myapp:"
    )
    cache_backend = RedisCacheBackend(redis_config)

    # Option 2: Using existing Redis client
    import redis.asyncio as redis
    redis_client = redis.Redis(host="localhost", port=6379)
    redis_config = RedisCacheBackendConfig(
        connection=redis_client,
        key_prefix="myapp:"
    )
    cache_backend = RedisCacheBackend(redis_config)

    # Basic operations with any backend
    await cache_backend.set("key", b"value", ttl=60)
    value = await cache_backend.get("key")
    await cache_backend.delete("key")
    await cache_backend.clear()
    await cache_backend.close()
"""

from .interface import CacheBackend
from .config import (
    MemoryCacheBackendConfig,
    RedisCacheBackendConfig,
    RedisConnectionConfig,
    CacheBackendConfig,
)
from .factory import from_config

__all__ = [
    "CacheBackend",
    "MemoryCacheBackendConfig",
    "RedisCacheBackendConfig",
    "RedisConnectionConfig",
    "CacheBackendConfig",
    "from_config",
]
