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
from typing import Awaitable, Callable

from .. import HTTPError
from ..middleware.interface import CallableMiddleware
from ..middleware.context import RequestContext
from ..errors import RetryLimitExceeded
from .config import RetryConfig
from .strategy import RetryStrategy
from .strategy.factory import from_config as retry_strategy_from_config
from rehttpx.telemetry import (
    retry_attempts_counter,
    retry_success_counter,
    retry_failure_counter,
    retry_wait_time_hist,
    retry_error_counter,
)
from rehttpx.logging import get_logger

logger = get_logger(__name__)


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
            request_id = context.request.id
            caught_status_exception = False
            try:
                result_context = await call_next(context)

                if result_context.response:
                    try:
                        result_context.response.raise_for_status()
                    except HTTPError as exc:
                        context.error = exc
                        caught_status_exception = True
                        raise exc

                # If we succeeded after at least one retry, count as retry_success
                if attempt_number > 0:
                    retry_success_counter.add(1)
                return result_context
            except Exception as e:
                logger.warning(
                    "Error during request processing",
                    extra={
                        "event": "request_error",
                        "request_id": str(request_id),
                        "attempt": attempt_number,
                        "error": str(e),
                    },
                )
                logger.debug(
                    "Full error details",
                    extra={
                        "event": "request_error_details",
                        "request_id": str(request_id),
                        "attempt": attempt_number,
                    },
                    exc_info=e,
                )
                should_retry = self._retry.should_retry(
                    attempt_number, e, context.response
                )
                # Record retry attempt and error type
                retry_attempts_counter.add(1)
                retry_error_counter.add(1, {"type": type(e).__name__})
                if not should_retry:
                    if getattr(should_retry, "max_attempts_reached", False):
                        # If all retries failed, count as retry_failure
                        retry_failure_counter.add(1)
                        message = f"Max retries exceeded for request: {context.request.method} {context.request.url}"
                        raise RetryLimitExceeded(
                            message=message, request=context.request, original_error=e
                        )
                    else:
                        if caught_status_exception:
                            return context
                        raise e
                retry_delay = self._retry.get_delay(attempt_number, e, context.response)
                # Record wait time before next retry
                retry_wait_time_hist.record(retry_delay * 1000)
                logger.debug(
                    "Retry scheduled",
                    extra={
                        "event": "retry_scheduled",
                        "request_id": str(request_id),
                        "attempt": attempt_number,
                        "next_attempt": attempt_number + 1,
                        "url": str(context.request.url),
                        "backoff_seconds": retry_delay,
                        "status_on_failure": getattr(context.error, "status_code", None)
                        if context.error
                        else (
                            context.response.status_code if context.response else None
                        ),
                        "error_on_failure": type(context.error).__name__
                        if context.error
                        else None,
                    },
                )
                await asyncio.sleep(retry_delay)
                logger.debug(
                    "Proceeding to next attempt",
                    extra={
                        "event": "retry_next_attempt",
                        "request_id": str(request_id),
                        "attempt": attempt_number + 1,
                    },
                )
                attempt_number += 1
