"""
Cache backend subpackage for **rehttpx**.

This subpackage contains everything related to HTTP response caching:

• :class:`~rehttpx.cache.backend.interface.CacheBackend` – the minimal async
  protocol every storage backend must follow.
• Built-in backends:
    – :pymod:`rehttpx.cache.backend.memory`  (process-local storage)
    – :pymod:`rehttpx.cache.backend.redis`   (distributed storage)
• Dataclass configurations for each backend (exported here for convenience).
• :func:`~rehttpx.cache.backend.factory.from_config` – factory helper that
  resolves a configuration object into a ready-to-use backend instance.

Quick start
-----------
In-memory backend via factory::

    >>> from rehttpx.cache.backend import MemoryCacheBackendConfig, from_config
    >>> backend = from_config(MemoryCacheBackendConfig(max_size=100))
    >>> await backend.initialize()

Redis backend with custom connection::

    >>> from rehttpx.cache.backend import (
    ...     RedisCacheBackendConfig,
    ...     RedisConnectionConfig,
    ...     from_config,
    ... )
    >>> from rehttpx.util.secret import Secret
    >>> conn = RedisConnectionConfig(password=Secret("s3cr3t"))
    >>> backend = from_config(RedisCacheBackendConfig(connection=conn))

Integrate into :class:`rehttpx.ReClient`::

    >>> from rehttpx import ReClient
    >>> from rehttpx.cache import CacheConfig
    >>> client = ReClient(cache=CacheConfig(backend=backend))

After obtaining a backend you can use it *manually* as well::

    >>> await backend.set("key", b"value", ttl=60)
    >>> data = await backend.get("key")
    >>> await backend.clear()
    >>> await backend.close()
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
