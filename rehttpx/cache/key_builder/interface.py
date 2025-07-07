"""
Protocol definition for cache key builders.

A *key builder* transforms an outgoing :class:`rehttpx.request.Request` into
a deterministic string used as the lookup key for the cache backend.  Custom
builders allow advanced cache partitioning (e.g., header-aware keys) or URL
normalization rules.

Example
-------
>>> from rehttpx.cache.key_builder import DefaultCacheKeyBuilder, KeyBuilderConfig
>>> builder = DefaultCacheKeyBuilder(KeyBuilderConfig(include_headers=True))
>>> key = builder(request)  # request is a rehttpx.request.Request instance
"""

from typing import Protocol, runtime_checkable, TYPE_CHECKING

if TYPE_CHECKING:
    from rehttpx.request import Request


@runtime_checkable
class CacheKeyBuilder(Protocol):
    """Callable contract for cache key generation.

    Implementations *must* be **pure** functions of the input request—i.e.
    repeated calls with the same request yield identical keys, and they must
    not mutate the request.

    Cache key builders generate unique keys for caching HTTP responses based on
    request properties. They determine which aspects of the request (method, URL,
    headers, body, etc.) are included in the key and how they are normalized.

    Implementations of this protocol can encapsulate different key building strategies,
    such as including different request components, normalizing parameters, or
    using different hashing algorithms.
    """

    def __call__(self, request: "Request") -> str:
        """Generate a cache key for a request.

        Args:
            request: The request to generate a cache key for

        Returns:
            A string cache key that uniquely identifies the request for caching
        """
        ...
