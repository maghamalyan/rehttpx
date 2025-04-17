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
import logging
from typing import Awaitable, Callable

from ..middleware.interface import CallableMiddleware
from ..middleware.context import RequestContext
from ..errors import HTTPError, RetryLimitExceeded
from ..metrics import MetricKeys
from .config import RetryConfig
from .strategy import RetryStrategy
from .strategy.factory import from_config as retry_strategy_from_config
from ..middleware.logging import log_middleware_event

logger = logging.getLogger("rehttpx")


class RetryMiddleware(CallableMiddleware):
    """Callable middleware for retrying failed requests.

    This middleware implements the LifecycleMiddleware protocol to provide
    automatic retry functionality for failed HTTP requests. It delegates
    retry decisions and backoff calculations to a configurable RetryStrategy.
    """

    def __init__(self, retry: RetryConfig | RetryStrategy):
        """
        Args:
            retry: Either a RetryConfig or a RetryStrategy instance.
        """
        if isinstance(retry, RetryStrategy):
            self._retry = retry
        else:
            self._retry = retry_strategy_from_config(retry)

    async def __call__(
        self,
        context: RequestContext,
        call_next: Callable[[RequestContext], Awaitable[RequestContext]],
    ) -> RequestContext:
        """Process the request, handling retries via the RetryStrategy."""
        attempt_number = 0

        while True:
            context.error = None
            context.response = None
            request_id = context.request_id

            try:
                result_context = await call_next(context)
                return result_context
            except Exception as e:
                logger.warning(
                    f"[{request_id}] Error during request processing on attempt {attempt_number}: {e}",
                    exc_info=False,  # Less verbose logging
                )
                # Optional: More detailed logging at DEBUG level
                logger.debug(f"[{request_id}] Full error details:", exc_info=e)
                should_retry = self._retry.should_retry(
                    attempt_number, e, context.response
                )

                if not should_retry:
                    if should_retry.max_attempts_reached:
                        logger.error(f"[{request_id}] Raising RetryLimitExceeded.")
                        message = f"Max retries exceeded for request: {context.request.method} {context.request.url_str}"
                        raise RetryLimitExceeded(
                            message=message, request=context.request, original_error=e
                        )
                    else:
                        logger.error(f"[{request_id}] Raising original exception.")
                        raise e

                # Ask the strategy if we should retry based on this error
                retry_delay = self._retry.get_delay(attempt_number, e, context.response)

            # Update metrics
            context.metrics.retry_attempts = attempt_number
            if context.metrics_collector:
                await context.metrics_collector.record_middleware_metric(
                    MetricKeys.RETRY_ATTEMPTS,
                    value=1,
                )

            log_status = (
                context.error.status_code
                if isinstance(context.error, HTTPError)
                else (context.response.status_code if context.response else None)
            )
            log_error_type = type(context.error).__name__ if context.error else None

            log_middleware_event(
                request_id,
                "RetryMiddleware",
                "retry_scheduled",
                {
                    "attempt_number": attempt_number,  # Overall attempts including initial
                    # Strategy-specific details like count/max are logged by the strategy itself
                    "url": context.request.url_str,
                    "backoff_seconds": retry_delay,
                    "status_on_failure": log_status,
                    "error_on_failure": log_error_type,
                },
            )

            logger.info(
                f"[{request_id}] Waiting {retry_delay:.2f}s before next attempt (overall attempt {attempt_number + 1})."
            )

            await asyncio.sleep(retry_delay)
            logger.debug(f"[{request_id}] Proceeding to next attempt.")
            attempt_number += 1
