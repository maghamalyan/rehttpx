"""
Rate limiting middleware for controlling request frequency.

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

from pydantic import ValidationError

from .. import logging as http_logging
from ..config import RateLimitConfig
from ..errors.exceptions import SimpleRequest, RateLimitError, TokenBucketError
from ..metrics import MetricKeys
from ..models import RequestContext
from ..rate_limit import GlobalRateLimitManager
from .base import Middleware

logger = logging.getLogger("rehttpx")


class RateLimitMiddleware(Middleware):
    """Middleware for client-side rate limiting.

    This middleware uses token bucket algorithm to limit request rates
    at client-side. It supports global limiting per client as well as
    per-host limiting for finer control.
    """

    def __init__(
        self,
        config: RateLimitConfig,
        client_id: str = "default",
        raise_on_limit: bool = False,
    ):
        """Initialize the rate limit middleware.

        Args:
            config: Rate limit configuration
            client_id: Unique identifier for the client instance
            raise_on_limit: If True, immediately raise TokenBucketError when rate limit is exceeded
                           If False, wait for the appropriate time before continuing
        """
        self.calls_per_second = config.calls_per_second
        self.max_burst = config.max_burst
        self.scope = config.scope
        self.raise_on_limit = config.raise_on_limit
        self.client_id = client_id

        # Use the global rate limit manager
        self._rate_limit_manager = GlobalRateLimitManager()

    def _get_bucket_name(self, context: RequestContext, bucket) -> str:
        """Get a descriptive name for the token bucket.

        Returns:
            A string describing the bucket scope and limits
        """
        scope_str = f"{self.scope}"
        if self.scope == "client":
            scope_str += f":{self.client_id}"

        return f"{scope_str}@{self.calls_per_second}rps(burst:{self.max_burst})"

    async def process_request(self, context: RequestContext) -> RequestContext:
        """Apply rate limiting to requests.

        Gets the appropriate token bucket based on scope configuration,
        then tries to consume a token. If not enough tokens are available,
        either waits for the appropriate time or raises an exception,
        depending on the middleware configuration.

        Args:
            context: The request context

        Returns:
            The (possibly modified) request context

        Raises:
            TokenBucketError: If raise_on_limit=True and rate limit is exceeded
        """
        try:
            # Get the appropriate token bucket from the global manager based on scope
            if self.scope == "host":
                host = context.request.url.host or ""
                bucket_name = f"{self.scope}:{host}"
                bucket = await self._rate_limit_manager.get_host_bucket(
                    self.client_id, host, self.calls_per_second, self.max_burst
                )
            else:
                bucket = await self._rate_limit_manager.get_client_bucket(
                    self.client_id, self.calls_per_second, self.max_burst
                )
                bucket_name = self._get_bucket_name(context, bucket)

            # --- Add logging ---
            # print(f"DEBUG: Middleware {self.client_id}: Calling bucket.consume with raise_on_limit={self.raise_on_limit}")
            # --- End logging ---

            wait_time = await bucket.consume(
                tokens=1,
                raise_on_limit=self.raise_on_limit,
                bucket_name=bucket_name,
            )

            # If we had to wait, record it in metrics
            if wait_time > 0:
                wait_ms = wait_time * 1000

                # Log rate limiting
                http_logging.log_middleware_event(
                    context.request_id,
                    "RateLimitMiddleware",
                    "rate_limit",
                    {
                        "url": context.request.url,
                        "delay": wait_ms,
                        "bucket": bucket_name,
                    },
                )

                # Record metric in collector using the public API
                if context.metrics_collector:
                    await context.metrics_collector.record_middleware_metric(
                        MetricKeys.RATE_LIMITED
                    )
                    # Set the rate limited flag directly in context.metrics for immediate access
                    context.metrics.was_rate_limited = True

        except TokenBucketError as e:
            # Token bucket rate limit exceeded and we're configured to raise
            # Log the original error from the bucket
            logger.warning(
                f"[{context.request_id}] Token bucket rate limit exceeded: {e.bucket_name}, wait_time={e.wait_time}s"
            )
            # Add request info to the exception for potential later use/logging
            # Ensure the URL is valid (using HttpUrl from test setup helps)
            try:
                e.request = SimpleRequest(
                    method=context.request.method, url=context.request.url
                )
            except ValidationError as ve:
                logger.error(
                    f"[{context.request_id}] Failed to create SimpleRequest for error details: {ve} (URL: {context.request.url})"
                )
                e.request = None  # Avoid failing entirely if URL is somehow invalid

            # Set status code before assigning to context
            e.status_code = 429

            # Set the error on the context instead of re-raising
            context.error = e
            context.metrics.was_rate_limited = True  # Mark as rate limited

        except ValueError as e:
            # Token request exceeds maximum, set rate limit error
            simple_request = SimpleRequest(
                method=context.request.method, url=context.request.url
            )
            error = RateLimitError(
                message=f"Rate limit exceeded: {str(e)}",
                request=simple_request,
                details={"bucket_name": bucket_name},
            )
            context.error = error
            logger.warning(f"[{context.request_id}] Rate limit error: {error}")

        return context

    async def process_exception(self, context: RequestContext) -> RequestContext:
        """Process exceptions from rate limiting.

        This method handles any TokenBucketError exceptions that might be raised
        during request processing.

        Args:
            context: The request context containing the error in context.error

        Returns:
            The (possibly modified) request context
        """
        error = context.error
        if isinstance(error, TokenBucketError):
            # Log detailed information
            logger.info(
                f"[{context.request_id}] Rate limit enforced by token bucket "
                f"({error.bucket_name}), wait_time: {error.wait_time}s"
            )

        return context
