"""
Rate limiting middleware for HTTP request control.

This module provides the :class:`RateLimitMiddleware` component that implements
client-side rate limiting using the token bucket algorithm. The middleware
integrates seamlessly with the Rehttpx middleware pipeline to control request
frequency and prevent overwhelming target services.

Key Features:
* Token bucket algorithm with configurable burst capacity
* Per-client or per-host rate limiting scopes
* Automatic waiting or immediate failure on limit exceeded
* Comprehensive metrics and logging integration
* Thread-safe concurrent request handling

The middleware operates by intercepting requests before they reach the HTTP
transport layer, consuming tokens from rate limiting buckets, and either
allowing the request to proceed or handling rate limit violations according
to the configured behavior.
"""

from typing import Awaitable, Callable

from .. import TokenBucketError
from ..middleware.interface import CallableMiddleware
from ..middleware.context import RequestContext
from .config import RateLimitConfig
from rehttpx.telemetry import (
    rate_limit_requests_counter,
    rate_limit_limited_counter,
    rate_limit_wait_time_hist,
)
from ..state.manager import StateScope
from rehttpx.logging import get_logger

logger = get_logger(__name__)


class RateLimitMiddleware(CallableMiddleware):
    """Middleware component for client-side rate limiting.

    This middleware implements token bucket rate limiting to control the
    frequency of HTTP requests. It supports both global rate limiting
    (per client instance) and per-host rate limiting for fine-grained control.

    The middleware integrates with Rehttpx's telemetry system to provide
    comprehensive metrics on rate limiting behavior, including request counts,
    limit violations, and wait times.

    Features:
    * Configurable token bucket parameters (rate, burst capacity)
    * Flexible scoping (client-wide or per-destination-host)
    * Configurable behavior on limit exceeded (wait or fail)
    * Automatic metrics collection and structured logging
    * Thread-safe operation for concurrent requests

    Usage:
        Basic usage with ReClient::

            >>> from rehttpx.rate_limit import RateLimitConfig, RateLimitMiddleware
            >>>
            >>> config = RateLimitConfig(calls_per_second=10.0, max_burst=20)
            >>> middleware = RateLimitMiddleware(config)
            >>>
            >>> # Used automatically by ReClient when rate_limit config is provided
            >>> async with ReClient(rate_limit=config) as client:
            ...     response = await client.get("https://api.example.com")

        Manual middleware chain integration::

            >>> from rehttpx.middleware import MiddlewareChain
            >>>
            >>> chain = MiddlewareChain()
            >>> await chain.use(RateLimitMiddleware(config))
            >>>
            >>> async with ReClient(middleware=chain) as client:
            ...     response = await client.get("https://api.example.com")
    """

    def __init__(
        self,
        config: RateLimitConfig,
    ):
        """Initialize the rate limit middleware.

        Args:
            config: Rate limit configuration
        """
        self.scope = config.scope
        self.raise_on_limit = config.raise_on_limit
        self.limiter = config.get_limiter()

    async def __call__(
        self,
        context: RequestContext,
        call_next: Callable[[RequestContext], Awaitable[RequestContext]],
    ) -> RequestContext:
        """Process the request through this middleware.

        Args:
            context: The current request context
            call_next: Function to call the next middleware in the chain

        Returns:
            The processed request context
        """
        scope = StateScope.from_context(self.scope, context)

        # Record every request processed by the rate limiter
        rate_limit_requests_counter.add(1)

        # Try to consume a token
        try:
            wait_time = await self.limiter.consume(
                scope,
                tokens=1,
                raise_on_limit=self.raise_on_limit,
            )
        except TokenBucketError as e:
            # Log rate limit exceeded events
            logger.warning(
                "Rate limit exceeded",
                extra={
                    "event": "rate_limit_exceeded",
                    "request_id": str(context.request.id),
                    "url": str(context.request.url),
                    "bucket": self.limiter.get_name(scope),
                    "error": str(e),
                },
            )
            raise

        # If we had to wait, record it in metrics
        if wait_time > 0:
            wait_ms = wait_time * 1000

            logger.debug(
                "Rate limited",
                extra={
                    "event": "rate_limited",
                    "request_id": str(context.request.id),
                    "url": str(context.request.url),
                    "delay_ms": wait_ms,
                    "bucket": self.limiter.get_name(scope),
                },
            )

            rate_limit_limited_counter.add(1)
            rate_limit_wait_time_hist.record(wait_ms)

        return await call_next(context)
