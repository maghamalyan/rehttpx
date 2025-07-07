"""
Protocol definition for cache strategies.

A *strategy* dictates **if and how** a particular HTTP response gets cached.
Whereas the *backend* persists bytes, the strategy makes policy decisions.

This module defines the protocol interface that all cache strategies must implement.
Strategies determine when a request is cacheable, calculate TTLs, and handle
other caching policy decisions.
"""

from typing import Protocol, runtime_checkable, TYPE_CHECKING, Optional

if TYPE_CHECKING:
    from rehttpx.request import Request
    from rehttpx.response import Response
    from rehttpx.middleware.context import RequestContext


@runtime_checkable
class CacheStrategy(Protocol):
    """Decision-making contract for caching policy.

    Cache strategies determine when and how to cache HTTP responses. They implement
    policy decisions like determining if a request is cacheable, calculating TTL values,
    and other caching behaviors.

    Implementations of this protocol can encapsulate different caching policies,
    such as RFC-compliant caching, simplified caching, or custom domain-specific
    caching rules.

    Example
    -------
    >>> strategy = DefaultCacheStrategy()
    >>> cacheable = strategy.is_cacheable(context)
    """

    def is_cacheable(self, context: "RequestContext") -> bool:
        """Determine if a request/response is cacheable.

        Args:
            context: The request context containing request and optionally response

        Returns:
            True if the request/response is cacheable, False otherwise
        """
        ...

    def get_cache_ttl(self, response: Optional["Response"]) -> int:
        """Calculate the time-to-live (TTL) for a cacheable response.

        Args:
            response: The HTTP response to calculate TTL for

        Returns:
            TTL in seconds (0 means do not cache)
        """
        ...

    def should_revalidate(
        self, request: "Request", cached_response: "Response"
    ) -> bool:
        """Determine if a cached response needs revalidation before use.

        Args:
            request: The current request
            cached_response: The cached response to potentially use

        Returns:
            True if the cached response needs revalidation, False if it can be used as-is
        """
        ...
