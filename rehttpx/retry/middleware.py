"""
Retry middleware using the LifecycleMiddleware protocol.

This module provides a middleware component that automatically retries
failed HTTP requests based on configurable policies. It's designed to
handle transient failures like network issues, server errors, and rate
limiting with intelligent retry logic.

Key features:
- Configurable maximum retry attempts
- Exponential backoff with jitter for retry timing
- Status code-based retry decisions
- Method-based retry filtering (safe methods)
- Exception type-based retry decisions
- Support for Retry-After headers
- Customizable backoff parameters

The middleware can be configured to only retry specific HTTP methods
that are considered idempotent/safe (GET, HEAD, OPTIONS, etc.) and
to recognize specific status codes or exception types as retryable.
"""

import asyncio
import email.utils
import logging
import random
import time
from typing import Any, Awaitable, Callable, Dict, Optional

from ..middleware.interface import LifecycleMiddleware
from ..middleware.context import RequestContext
from ..config import RetryConfig
from ..errors import HTTPError, RetryLimitExceeded
from ..metrics import MetricKeys
from .. import logging as http_logging

logger = logging.getLogger("rehttpx")


class RetryMiddleware(LifecycleMiddleware):
    """Callable middleware for retrying failed requests.
    
    This middleware implements the LifecycleMiddleware protocol to provide
    automatic retry functionality for failed HTTP requests. It uses configurable
    policies to determine when to retry and how long to wait between attempts.
    """

    def __init__(
        self,
        config: RetryConfig,
    ):
        """Initialize the retry middleware.

        Args:
            config: Retry configuration
        """
        self.config = config
        self.max_retries = config.max_retries
        self.retry_statuses = config.retry_statuses
        self.retry_methods = config.retry_methods
        self.retry_exceptions = config.retry_exceptions
        self.backoff_factor = config.backoff_factor
        self.max_backoff = config.max_backoff
        self.jitter_ratio = min(
            max(config.jitter_ratio, 0.0), 1.0
        )  # Clamp between 0 and 1
        self.respect_retry_after = config.respect_retry_after_header
        logger.debug(f"RetryMiddleware initialized with config: {config}")

    async def initialize(self, config: Dict[str, Any]) -> None:
        """Initialize the middleware with configuration settings.
        
        This method performs any necessary setup for the retry middleware.
        
        Args:
            config: Dictionary containing configuration settings
        """
        # No initialization needed for retry middleware
        pass

    async def __call__(
        self,
        context: RequestContext,
        call_next: Callable[[RequestContext], Awaitable[RequestContext]]
    ) -> RequestContext:
        """Process the request through this middleware.

        Args:
            context: The current request context
            call_next: Function to call the next middleware in the chain

        Returns:
            The processed request context
        """
        # Track retry count in context
        retry_count = 0
        
        while True:
            try:
                # Call the next middleware in the chain
                return await call_next(context)
                
            except Exception as e:
                # Store the error in the context
                context.error = e
                
                # Process the exception - decide whether to retry
                request_id = context.request_id
                error = context.error
                logger.error(
                    f"[{request_id}] Error processing request: {error}", exc_info=error
                )
                
                # Check if exception is retryable BEFORE incrementing count
                if not self._is_retryable(context):
                    logger.debug(f"[{request_id}] Exception not retryable, raising.")
                    raise
                
                # Increment retry count
                retry_count += 1
                context.metrics.retry_attempts = retry_count

                # Record retry in metrics collector
                if context.metrics_collector:
                    await context.metrics_collector.record_middleware_metric(
                        MetricKeys.RETRY_ATTEMPTS
                    )

                logger.info(f"[{request_id}] Retry attempt {retry_count}/{self.max_retries}")

                # Check if we've reached max retries
                if retry_count > self.max_retries:
                    logger.warning(f"[{request_id}] Max retries reached ({self.max_retries})")
                    message = f"Max retries ({self.max_retries}) exceeded for request: {context.request.method} {context.request.url_str}"

                    # Create RetryLimitExceeded with original error properly set
                    raise RetryLimitExceeded(
                        message=message, request=context.request, original_error=error
                    )

                # Calculate backoff time
                retry_after = self._get_retry_after(context)
                backoff = self._calculate_backoff(retry_count, retry_after)

                # Determine if we're using server-specified retry time
                retry_source = (
                    "server (Retry-After)" if retry_after is not None else "calculated"
                )

                # Adjust timeout for this retry attempt if configured
                self._adjust_timeout_for_retry(context, retry_count)

                # Log retry attempt
                http_logging.log_middleware_event(
                    context.request_id,
                    "RetryMiddleware",
                    "retry",
                    {
                        "attempt": retry_count,
                        "max_retries": self.max_retries,
                        "url": context.request.url,
                        "backoff": backoff,
                        "backoff_source": retry_source,
                        "status": (
                            context.error.status_code
                            if context.error and hasattr(context.error, "status_code")
                            else None
                        ),
                    },
                )

                logger.info(
                    f"[{request_id}] Retry {retry_count}/{self.max_retries} for {context.request.method} {context.request.url_str} "
                    f"with {backoff:.2f}s delay (using {retry_source} backoff)"
                )

                # Wait for backoff period
                await asyncio.sleep(backoff)

                # Clear error to retry the request
                context.error = None
                context.response = None
                logger.debug(f"[{request_id}] Clearing error/response for retry.")

    async def shutdown(self) -> None:
        """Clean up resources used by the middleware.
        
        This method handles any necessary cleanup when the middleware is being removed.
        """
        # No cleanup needed for retry middleware
        pass

    def _adjust_timeout_for_retry(
        self, context: RequestContext, retry_count: int
    ) -> None:
        """
        Adjust timeout settings for retry attempts based on configuration.

        This method applies per-attempt timeout adjustments if enabled in the config.
        For each retry, the timeout can be adjusted to be shorter or use a specific
        per-attempt value to avoid keeping connections open too long.

        Args:
            context: The request context
            retry_count: Current retry attempt count
        """
        # Only adjust if per-attempt timeouts are enabled
        if not self.config.use_per_attempt_timeout:
            return

        # Get timeout configuration from the global client config
        client_config = context.config
        if not client_config or not hasattr(client_config, "timeout"):
            return

        # Get the current timeout settings
        timeout_config = client_config.timeout

        # If there's a specific per-attempt timeout defined in the TimeoutConfig, use it
        if (
            hasattr(timeout_config, "default_per_attempt")
            and timeout_config.default_per_attempt is not None
        ):
            # Use the predefined per-attempt timeout
            context.request.config["timeout"] = timeout_config.default_per_attempt
            logger.debug(
                f"Using configured per-attempt timeout of {timeout_config.default_per_attempt}s "
                f"for retry {retry_count}"
            )
            return

        # Otherwise, apply the timeout factor to the original timeout
        if isinstance(timeout_config, (int, float)):
            # Simple float timeout
            original_timeout = float(timeout_config)
            adjusted_timeout = original_timeout * self.config.per_attempt_timeout_factor
            context.request.config["timeout"] = adjusted_timeout
            logger.debug(
                f"Adjusted timeout from {original_timeout}s to {adjusted_timeout}s "
                f"for retry {retry_count}"
            )
        elif hasattr(timeout_config, "total") and timeout_config.total is not None:
            # TimeoutConfig with total
            adjusted_timeout = (
                timeout_config.total * self.config.per_attempt_timeout_factor
            )
            context.request.config["timeout"] = adjusted_timeout
            logger.debug(
                f"Adjusted total timeout from {timeout_config.total}s to {adjusted_timeout}s "
                f"for retry {retry_count}"
            )

    def _is_retryable(self, context: RequestContext) -> bool:
        """Check if the current error is retryable."""
        request_id = getattr(context, "request_id", "unknown")
        logger.debug(f"[{request_id}] _is_retryable check starting...")

        error = context.error
        request = context.request

        logger.debug(
            f"  Error: {repr(error)} (type: {type(error)})"
            if error
            else "  Error: None"
        )
        logger.debug(f"  Request method: {request.method if request else 'None'}")
        logger.debug(f"  Self retry methods: {self.retry_methods}")
        logger.debug(f"  Self retry statuses: {self.retry_statuses}")
        logger.debug(f"  Self retry exceptions: {self.retry_exceptions}")

        # No error, not retryable
        if error is None:
            logger.debug("  Result: False (No error)")
            return False

        if not request:
            # Should not happen in normal flow, but safeguard
            logger.debug("  Result: False (No request)")
            return False

        # Method must be in retry_methods
        if request.method not in self.retry_methods:
            logger.debug(
                f"  Result: False (Method '{request.method}' not in retry_methods)"
            )
            return False

        # 1. Check explicitly configured retryable exception types FIRST
        for exc_type in self.retry_exceptions:
            logger.debug(f"    Checking isinstance({type(error)}, {exc_type})")
            if isinstance(error, exc_type):
                logger.debug(
                    f"  Result: True (Error is instance of {exc_type} in retry_exceptions)"
                )
                return True

        # 2. If it's an HTTPError (and not handled above), delegate to its own is_retryable logic
        if isinstance(error, HTTPError):
            result = error.is_retryable(self.config)
            logger.debug(f"  Result: {result} (HTTPError.is_retryable decided)")
            return result

        logger.debug("  Result: False (Default - no match)")
        return False

    def _get_retry_after(self, context: RequestContext) -> Optional[float]:
        """
        Extract Retry-After header value if present.

        This method handles both integer seconds and HTTP date formats for the
        Retry-After header according to RFC 7231, Section 7.1.1.2.
        """
        if not self.respect_retry_after:
            return None

        # Try getting response from context first
        response = getattr(context, "response", None)

        # If no response on context, try getting it from the error object if it's an HTTPError
        if not response and isinstance(context.error, HTTPError):
            response = getattr(context.error, "response", None)

        # If still no response, we cannot extract the header.
        if not response:
            return None

        # Now we know response exists and is not None
        retry_after = response.headers.get("Retry-After")
        if not retry_after or not retry_after.strip():
            return None

        # Try parsing as integer seconds first (more common)
        try:
            seconds = float(retry_after.strip())
            # Sanity check - retry value should be positive and reasonable
            if seconds < 0:
                logger.warning(f"Negative Retry-After value: {seconds}, using 0")
                return 0
            if seconds > 86400:  # 24 hours in seconds
                logger.warning(
                    f"Extremely large Retry-After value: {seconds}, capping at 24h"
                )
                return 86400

            return seconds
        except ValueError:
            # Not a number, try as HTTP date
            pass

        # Try parsing as HTTP date format (RFC 7231, Section 7.1.1.2)
        try:
            # Parse the HTTP date format (e.g., "Wed, 21 Oct 2015 07:28:00 GMT")
            retry_date_tuple = email.utils.parsedate_tz(retry_after)
            if retry_date_tuple is None:
                logger.warning(f"Invalid Retry-After header format: {retry_after}")
                return None

            # Convert to timestamp with timezone handling
            try:
                retry_timestamp = email.utils.mktime_tz(retry_date_tuple)
            except (OverflowError, ValueError) as e:
                logger.warning(f"Invalid timestamp in Retry-After: {e}")
                return None

            # Calculate seconds from now
            current_timestamp = time.time()
            retry_seconds = retry_timestamp - current_timestamp

            # Ensure we don't wait negative time (if the date is in the past)
            # Also cap very large values to avoid extremely long waits
            if retry_seconds < 0:
                logger.warning("Retry-After date is in the past, using 0")
                return 0
            elif retry_seconds > 86400:  # 24 hours
                logger.warning(
                    f"Retry-After date too far in future: {retry_seconds}s, capping at 24h"
                )
                return 86400

            logger.debug(
                f"Parsed Retry-After as HTTP date, waiting for {retry_seconds:.2f}s"
            )
            return retry_seconds

        except (ValueError, TypeError, OverflowError) as e:
            logger.warning(f"Failed to parse Retry-After header: {e}")
            return None

    def _calculate_backoff(
        self, retry_count: int, retry_after: Optional[float] = None
    ) -> float:
        """Calculate backoff time with exponential backoff and jitter."""
        if retry_after is not None:
            return float(retry_after)

        # Calculate base backoff: factor * (2 ^ (retry - 1))
        backoff = self.backoff_factor * (2 ** (retry_count - 1))

        # Add jitter: random value between 0 and backoff * jitter_ratio
        jitter = random.uniform(0, backoff * self.jitter_ratio)

        return min(float(backoff + jitter), self.max_backoff)