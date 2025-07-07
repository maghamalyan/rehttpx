"""
Cache *key builder* subpackage for **rehttpx**.

Key builders produce **stable identifiers** for HTTP requests so that cache
storage can quickly look-up responses.  Different strategies allow tweaking
which request attributes matter (method, URL, query order, headers, body…).

Quick start
-----------
    >>> from rehttpx.cache.key_builder import DefaultCacheKeyBuilder, KeyBuilderConfig
    >>> builder = DefaultCacheKeyBuilder(KeyBuilderConfig(include_headers=True))

Integrate with the client::
    >>> from rehttpx import ReClient
    >>> from rehttpx.cache import CacheConfig
    >>> client = ReClient(cache=CacheConfig(key_builder=builder))
"""

from .interface import CacheKeyBuilder
from .default import DefaultCacheKeyBuilder
from .config import KeyBuilderConfig
from .utils import normalize_query_params

__all__ = [
    "CacheKeyBuilder",
    "DefaultCacheKeyBuilder",
    "KeyBuilderConfig",
    "normalize_query_params",
]
