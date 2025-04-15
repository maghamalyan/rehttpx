"""
Cache backend module for rehttpx.

This module provides cache backend implementations for storing HTTP responses.
It defines a protocol interface that all cache backends must implement and
provides concrete implementations for memory and Redis.

Usage:
    # Using the memory cache backend
    from rehttpx.cache.backend import MemoryCacheBackend
    from rehttpx.config import MemoryCacheOptions

    memory_config = MemoryCacheOptions(max_size=100)
    cache_backend = MemoryCacheBackend(memory_config)

    # Using the Redis cache backend
    from rehttpx.cache.backend import RedisCacheBackend
    from rehttpx.config import RedisCacheOptions

    redis_config = RedisCacheOptions(
        host="localhost",
        port=6379,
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
from .config import MemoryCacheBackendConfig, RedisCacheBackendConfig

__all__ = [
    "CacheBackend",
    "MemoryCacheBackendConfig",
    "RedisCacheBackendConfig",
]
