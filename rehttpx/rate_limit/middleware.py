"""
Rate limiting middleware using the LifecycleMiddleware protocol.

This module provides a middleware component that implements client-side rate
limiting using the token bucket algorithm. Rate limiting helps prevent
overwhelming target services with too many requests and can be used to
comply with API rate limits.

Key features:
- Configurable requests per second with burst capacity
- Different scoping options (per client or per host)
- Shared rate limiting state across client instances
- Automatic handling of rate limit errors
- Integration with metrics collection
- Safe concurrency handling

Rate limiting can be applied at different levels of granularity through
the scope setting, allowing either global limits per client or more refined
limits per target host.
"""

import logging
from typing import Awaitable, Callable

from ..middleware.interface import CallableMiddleware
from ..middleware.context import RequestContext
from ..metrics import MetricKeys
from .config import RateLimitConfig
from ..middleware.logging import log_middleware_event
from ..state.manager import StateScope

logger = logging.getLogger("rehttpx")


class RateLimitMiddleware(CallableMiddleware):
    """Callable middleware for client-side rate limiting.

    This middleware implements the LifecycleMiddleware protocol to provide
    client-side rate limiting using the token bucket algorithm. It supports
    global limiting per client as well as per-host limiting for finer control.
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

        # Try to consume a token
        wait_time = await self.limiter.consume(
            scope,
            tokens=1,
            raise_on_limit=self.raise_on_limit,
        )

        # If we had to wait, record it in metrics
        if wait_time > 0:
            wait_ms = wait_time * 1000

            # Log rate limiting
            log_middleware_event(
                context.request_id,
                "RateLimitMiddleware",
                "rate_limit",
                {
                    "url": context.request.url,
                    "delay": wait_ms,
                    "bucket": self.limiter.get_name(scope),
                },
            )

            # Record metric in collector
            if context.metrics_collector:
                await context.metrics_collector.record_middleware_metric(
                    MetricKeys.RATE_LIMITED
                )
                # Set the rate limited flag directly in context.metrics
                context.metrics.was_rate_limited = True

        # Call the next middleware in the chain
        return await call_next(context)
