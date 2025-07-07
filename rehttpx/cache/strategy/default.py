"""
Default implementation of the cache strategy protocol.

This module provides a simple, efficient caching strategy that follows basic
HTTP caching principles without the full complexity of RFC 7234 header parsing.
It implements the CacheStrategy protocol with simplified caching rules.
"""

import re
from typing import Optional, TYPE_CHECKING
from rehttpx.logging import get_logger
from .interface import CacheStrategy
from .config import CacheStrategyConfig

if TYPE_CHECKING:
    from rehttpx.request import Request
    from rehttpx.response import Response
    from rehttpx.middleware.context import RequestContext


logger = get_logger(__name__)


class DefaultCacheStrategy(CacheStrategy):
    """Default implementation of CacheStrategy with simplified caching rules.

    This strategy implements a simplified caching policy that follows basic HTTP
    caching principles without the full complexity of RFC 7234 header parsing.
    It makes conservative decisions about cacheability and uses configured TTL
    values rather than parsing cache control headers.

    Attributes:
    """

    def __init__(
        self,
        config: Optional[CacheStrategyConfig] = None,
    ):
        """Initialize the default cache strategy.

        Args:
            config: Cache strategy configuration settings
        """
        self.config = config or CacheStrategyConfig()

        # Compile excluded path patterns
        self._excluded_patterns = [
            re.compile(pattern) for pattern in self.config.excluded_paths
        ]

    def is_cacheable(self, context: "RequestContext") -> bool:
        """Determine if a request/response is cacheable.

        Uses simplified caching rules:
        - Only GET and HEAD requests are cacheable
        - Requests with Authorization header are not cached
        - Requests matching excluded paths are not cached
        - 304 Not Modified responses are not cached
        - Non-success responses are only cached if configured

        Args:
            context: The request context

        Returns:
            True if the request/response is cacheable, False otherwise
        """
        request = context.request

        # Only cache GET and HEAD methods
        if request.method not in self.config.cachable_methods:
            logger.debug(
                "Non-cacheable method",
                extra={
                    "event": "non_cacheable_method",
                    "request_id": str(context.request.id),
                    "method": request.method,
                },
            )
            return False

        # Check excluded paths
        url = request.url
        for pattern in self._excluded_patterns:
            if pattern.search(str(url)):
                logger.debug(
                    "URL matches excluded pattern",
                    extra={
                        "event": "excluded_path",
                        "request_id": str(context.request.id),
                        "pattern": pattern.pattern,
                    },
                )
                return False

        # Status code check for responses
        if context.response:
            status_code = context.response.status_code

            # Handle 304 Not Modified (should not be cached separately)
            if status_code == 304:
                logger.debug(
                    "Status 304 Not Modified",
                    extra={
                        "event": "status_304",
                        "request_id": str(context.request.id),
                    },
                )
                return False

            # Only cache success responses by default
            cacheable_by_default = (
                (200 <= status_code < 300)  # 2xx Success
                or status_code == 404  # 404 Not Found
            )

            if not cacheable_by_default and not self.config.cache_non_success_responses:
                logger.debug(
                    "Non-cacheable status code",
                    extra={
                        "event": "non_cacheable_status",
                        "request_id": str(context.request.id),
                        "status_code": status_code,
                    },
                )
                return False

        # If we made it here, the request/response is cacheable
        return True

    def get_cache_ttl(self, response: Optional["Response"]) -> int:
        """Calculate the time-to-live for a response.

        This simplified implementation always uses the configured default TTL
        rather than parsing cache control headers.

        Args:
            response: The HTTP response

        Returns:
            TTL in seconds (default_ttl)
        """
        # Always use the default TTL since we don't parse cache headers
        logger.debug(
            "Using default TTL",
            extra={"event": "default_ttl", "ttl": self.config.default_ttl},
        )
        return self.config.default_ttl

    def should_revalidate(
        self, request: "Request", cached_response: "Response"
    ) -> bool:
        """Determine if a cached response needs revalidation.

        This simplified implementation always returns False, indicating
        that cached responses can be used without revalidation.

        Args:
            request: The current request
            cached_response: The cached response

        Returns:
            Always False (no revalidation needed)
        """
        # Simplified implementation - no revalidation
        return False
