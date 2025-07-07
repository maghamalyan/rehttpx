"""
Cache compression subpackage for **rehttpx**.

This namespace hosts pluggable *compression strategies* that reduce the
size of cached HTTP response bodies before storing them in the chosen
backend.  Compression is **transparent** to callers—the middleware applies
it automatically when a strategy is configured.

Components
----------
• :class:`~rehttpx.cache.compression.interface.CacheCompressionStrategy` –
  minimal protocol all strategies must follow.
• :class:`~rehttpx.cache.compression.default.DefaultCacheCompressionStrategy`
  – zlib-based reference implementation.
• :func:`~rehttpx.cache.compression.factory.from_config` – resolve a
  :class:`~rehttpx.cache.compression.config.CacheCompressionConfig` into a
  concrete strategy instance.

Quick start
-----------
Create a zlib strategy with default settings::

    >>> from rehttpx.cache.compression.factory import from_config
    >>> from rehttpx.cache.compression.config import CacheCompressionConfig
    >>> strategy = from_config(CacheCompressionConfig())  # uses default config

Custom configuration::

    >>> from rehttpx.cache.compression import DefaultCacheCompressionStrategy
    >>> from rehttpx.cache.compression.config import CacheCompressionConfig
    >>> cfg = CacheCompressionConfig(compression_level=6, min_size=1024)
    >>> strategy = DefaultCacheCompressionStrategy(cfg)

Wiring into the client::

    >>> from rehttpx import ReClient
    >>> from rehttpx.cache import CacheConfig
    >>> from rehttpx.cache.backend import MemoryCacheBackendConfig, from_config as backend_factory
    >>> cache_backend = backend_factory(MemoryCacheBackendConfig())
    >>> client = ReClient(cache=CacheConfig(backend=cache_backend, compression=strategy))
"""

from .interface import CacheCompressionStrategy
from .default import DefaultCacheCompressionStrategy
from .config import CacheCompressionConfig

__all__ = [
    "CacheCompressionStrategy",
    "DefaultCacheCompressionStrategy",
    "CacheCompressionConfig",
]
