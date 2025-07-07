"""
Retry middleware for intelligent request retry handling.

This module provides the :class:`RetryMiddleware` component that implements
sophisticated retry logic for HTTP requests. The middleware automatically
handles transient failures using configurable policies, exponential backoff,
and intelligent decision-making to improve request reliability.

Key Features:
* Configurable retry attempts with exponential backoff and jitter
* Method-based retry filtering for safety (idempotent methods by default)
* Status code and exception-based retry conditions
* Retry-After header support for server-guided timing
* Comprehensive telemetry integration with metrics and structured logging
* Thread-safe operation for high-concurrency environments

The middleware integrates seamlessly with Rehttpx's middleware pipeline,
intercepting failed requests and applying retry logic before propagating
failures to the application layer. It respects server timing hints and
uses jitter to prevent thundering herd problems.
"""

import asyncio
from typing import Awaitable, Callable

from ..middleware.interface import CallableMiddleware
from ..middleware.context import RequestContext
from ..errors import RetryLimitExceeded, HTTPError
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
    """Middleware component for intelligent HTTP request retry handling.

    This middleware implements sophisticated retry logic to automatically
    handle transient failures in HTTP requests. It uses configurable retry
    strategies and backoff algorithms to improve request reliability while
    preventing server overload and thundering herd problems.

    The middleware operates by intercepting failed requests and evaluating
    whether they should be retried based on the configured policy. It
    supports method-based filtering, status code evaluation, exception
    analysis, and server-provided retry timing hints.

    Features:
    * Configurable retry policies (attempts, methods, status codes)
    * Exponential backoff with jitter to prevent synchronized retries
    * Retry-After header support for server-guided timing
    * Exception-based retry decisions for network failures
    * Comprehensive metrics collection and structured logging
    * Thread-safe operation for concurrent request handling

    Safety:
    * Only retries idempotent methods by default (GET, HEAD, OPTIONS)
    * Respects maximum retry limits to prevent infinite loops
    * Uses jitter to distribute retry attempts over time
    * Integrates with circuit breaker patterns via telemetry

    Usage:
        Basic usage with ReClient::

            >>> from rehttpx.retry import RetryConfig, RetryMiddleware
            >>>
            >>> config = RetryConfig(max_retries=3, backoff_factor=0.5)
            >>> middleware = RetryMiddleware(config)
            >>>
            >>> # Used automatically by ReClient when retry config is provided
            >>> async with ReClient(retry=config) as client:
            ...     response = await client.get("https://api.example.com")

        Manual middleware chain integration::

            >>> from rehttpx.middleware import MiddlewareChain
            >>>
            >>> chain = MiddlewareChain()
            >>> await chain.use(RetryMiddleware(config))
            >>>
            >>> async with ReClient(middleware=chain) as client:
            ...     response = await client.get("https://api.example.com")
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
