"""
Top-level namespace for Rehttpx caching.

Import conveniences are re-exported here so users can do::

    >>> from rehttpx.cache import CacheConfig, MemoryCacheBackendConfig
    >>> cfg = CacheConfig(backend=MemoryCacheBackendConfig())
    >>> client = ReClient(cache=cfg)

This module provides caching components that store HTTP responses for reuse,
reducing network traffic and improving performance. The module includes:

- Backend implementations (memory and Redis)
- Strategy components for controlling caching policies
- Key builders for creating cache keys from requests
- Compression strategies for reducing storage requirements
- Middleware for integrating caching into request flows

Each component follows a protocol-based design pattern, allowing for
easy customization and extension.
"""

from .backend import CacheBackend
from .config import CacheConfig
from .backend.config import (
    MemoryCacheBackendConfig,
    RedisCacheBackendConfig,
    RedisConnectionConfig,
)
from .middleware import CacheMiddleware

__all__ = [
    "CacheBackend",
    "CacheMiddleware",
    "CacheConfig",
    "MemoryCacheBackendConfig",
    "RedisCacheBackendConfig",
    "RedisConnectionConfig",
]
