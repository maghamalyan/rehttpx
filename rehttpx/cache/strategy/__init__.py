"""
Cache *strategy* subpackage for **rehttpx**.

A *cache strategy* encapsulates **policy**: *when* should a request/response
be cached and *for how long*.  The default implementation is kept simple but
you can plug in RFC-compliant or domain-specific strategies.

Quick start
-----------
>>> from rehttpx.cache.strategy import DefaultCacheStrategy
>>> strategy = DefaultCacheStrategy()
>>> # wire into client
>>> from rehttpx import ReClient
>>> from rehttpx.cache import CacheConfig
>>> client = ReClient(cache=CacheConfig(strategy=strategy))

"""

from .default import DefaultCacheStrategy
from .interface import CacheStrategy

__all__ = ["CacheStrategy", "DefaultCacheStrategy"]
