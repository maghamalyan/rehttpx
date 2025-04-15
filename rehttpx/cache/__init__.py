"""
Cache backend implementations for rehttpx.

This module provides cache implementations that store HTTP responses for reuse,
reducing network traffic and improving performance. The module includes:

- CacheBackend: Abstract base class defining the cache interface
- MemoryCacheBackend: Local in-memory cache implementation
- RedisCacheBackend: Distributed Redis-based cache implementation

Each implementation follows the CacheBackend interface, allowing them to be used
interchangeably by the CacheMiddleware component. Cache backends handle TTL-based
expiration, proper resource management, and efficient storage/retrieval.
"""

from .base import CacheBackend
from .memory import MemoryCacheBackend
from .redis_cache import RedisCacheBackend
from .middleware import CacheMiddleware

__all__ = [
    "CacheBackend",
    "MemoryCacheBackend",
    "RedisCacheBackend",
    "CacheMiddleware",
]
