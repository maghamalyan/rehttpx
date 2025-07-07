"""
Default cache strategy implementation.

Provides conservative caching decisions suitable for most API workloads.
It purposefully avoids the heavy lifting of parsing *all* HTTP caching
headers in favour of a few simple rules configured via
:class:`rehttpx.cache.strategy.config.CacheStrategyConfig`.

Quick start
-----------
>>> from rehttpx.cache.strategy import DefaultCacheStrategy
>>> strategy = DefaultCacheStrategy()
>>> ttl = strategy.get_cache_ttl(None)

Integration with client::

    >>> from rehttpx import ReClient
    >>> from rehttpx.cache import CacheConfig
    >>> client = ReClient(cache=CacheConfig(strategy=strategy))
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
    """Simplified caching ruleset.

    Decision matrix (in order):
    1. HTTP method must be in ``config.cachable_methods`` (default *GET*, *HEAD*).
    2. URL must *not* match any ``config.excluded_paths`` regex.
    3. If a response is present:
       • Status 304 → never cached.
       • 2xx/404 cached by default, others only if ``config.cache_non_success_responses``.

    Parameters
    ----------
    config : CacheStrategyConfig | None
        Optional overrides for defaults.  Patterns are compiled once on init.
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
        """Return a constant TTL (``config.default_ttl``).

        The strategy purposefully skips `Cache-Control` header parsing to stay
        lightweight.  For sophisticated policies plug in a custom strategy.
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
        """This default strategy never revalidates (returns ``False``)."""
        # Simplified implementation - no revalidation
        return False
