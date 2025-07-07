"""Factory utilities for cache backend instantiation.

This module provides a single helper, :func:`from_config`, that converts a
backend **configuration dataclass** into a fully-initialized cache backend
instance implementing the :class:`~rehttpx.cache.backend.CacheBackend`
protocol.

The factory isolates backend-specific import logic so that users can depend
only on the *configuration* type without importing the heavy runtime
dependencies of every backend (e.g. *redis*).  This avoids optional
dependency issues and keeps autocompletion clean.

Supported backends
------------------
– :class:`~rehttpx.cache.backend.memory.MemoryCacheBackend` via
  :class:`~rehttpx.cache.backend.config.MemoryCacheBackendConfig`
– :class:`~rehttpx.cache.backend.redis.RedisCacheBackend` via
  :class:`~rehttpx.cache.backend.config.RedisCacheBackendConfig`

Examples
--------
Basic in-memory cache::

    >>> from rehttpx.cache.backend.factory import from_config
    >>> from rehttpx.cache.backend import MemoryCacheBackendConfig
    >>> backend = from_config(MemoryCacheBackendConfig(max_size=500))
    >>> await backend.initialize()

Redis cache using a connection URL::

    >>> from rehttpx.cache.backend.factory import from_config
    >>> from rehttpx.cache.backend import RedisCacheBackendConfig, RedisConnectionConfig
    >>> from rehttpx.util.secret import Secret
    >>> conn_cfg = RedisConnectionConfig(password=Secret("s3cr3t"))
    >>> redis_cfg = RedisCacheBackendConfig(connection=conn_cfg, key_prefix="api:")
    >>> backend = from_config(redis_cfg)
    >>> await backend.initialize()

Security
~~~~~~~
When using :class:`RedisCacheBackendConfig`, ensure that *TLS* is enabled in
your Redis deployment or that you use an encrypted tunnel (e.g. SSH or VPN)
because cached payloads may contain sensitive data such as authentication
headers.
"""

from .interface import CacheBackend
from .config import (
    CacheBackendConfig,
    MemoryCacheBackendConfig,
    RedisCacheBackendConfig,
)


def from_config(config: CacheBackendConfig) -> CacheBackend:
    """Instantiate a concrete cache backend from a configuration object.

    Parameters
    ----------
    config : CacheBackendConfig
        An instance of one of the supported configuration dataclasses.
        Currently accepted subclasses are:

        * :class:`MemoryCacheBackendConfig` → returns
          :class:`~rehttpx.cache.backend.memory.MemoryCacheBackend`
        * :class:`RedisCacheBackendConfig` → returns
          :class:`~rehttpx.cache.backend.redis.RedisCacheBackend`

    Returns
    -------
    CacheBackend
        A ready-to-use cache backend implementing the required async API.

    Raises
    ------
    ValueError
        If the configuration type is not recognised.  This usually
        indicates that the caller passed a custom config type without a
        corresponding backend implementation.

    Notes
    -----
    The backend is *not* initialised automatically.  Call
    :py:meth:`CacheBackend.initialize` before first use::

        backend = from_config(cfg)
        await backend.initialize()
    """
    if isinstance(config, MemoryCacheBackendConfig):
        from .memory import MemoryCacheBackend

        return MemoryCacheBackend(config)
    elif isinstance(config, RedisCacheBackendConfig):
        from .redis import RedisCacheBackend

        return RedisCacheBackend(config)
    else:
        raise ValueError(f"Unsupported cache backend configuration: {config}")
