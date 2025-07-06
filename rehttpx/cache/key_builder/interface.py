"""
Protocol definition for cache key builders.

This module defines the protocol interface that all cache key builders must implement.
Key builders are responsible for generating a unique key for caching based on a request.
"""

from typing import Protocol, runtime_checkable, TYPE_CHECKING

if TYPE_CHECKING:
    from rehttpx.request import Request


@runtime_checkable
class CacheKeyBuilder(Protocol):
    """Protocol defining the interface for cache key builders.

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
