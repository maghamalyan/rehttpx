"""
Circuit breaker middleware for fault tolerance.

This module implements the circuit breaker pattern as a middleware component,
helping to prevent cascading failures when communicating with failing services.
The middleware tracks failures and can "trip" (open the circuit) when a threshold
is reached, preventing further requests for a recovery period.

Key features:
- Configurable failure thresholds and recovery timeouts
- Automatic state transitions (closed -> open -> half-open -> closed)
- Path exclusion patterns for selective circuit breaking
- Scoped circuit breakers (per client or per host)
- Integration with global circuit breaker state management
- Failure tracking for both status codes and exceptions

When the circuit is open, requests are rejected immediately with a CircuitBreakerError,
preventing unnecessary load on a failing service and providing fast failure responses.
"""

import logging
import re

from .. import logging as http_logging
from ..circuit_breaker.breaker import CircuitBreaker, GlobalCircuitBreakerManager
from ..config import CircuitBreakerConfig
from ..errors import CircuitBreakerError, HTTPError
from ..errors.exceptions import SimpleRequest
from ..metrics import MetricKeys
from ..models import RequestContext
from .base import Middleware

logger = logging.getLogger("rehttpx")


class CircuitBreakerMiddleware(Middleware):
    """Middleware implementing the circuit breaker pattern."""

    def __init__(
        self,
        config: CircuitBreakerConfig,
        client_id: str = "default",
        manager: GlobalCircuitBreakerManager | None = None,
    ):
        """Initialize the circuit breaker middleware.

        Args:
            config: Circuit breaker configuration
            client_id: Unique identifier for the client instance
            manager: Optional circuit breaker manager instance.
                     If None, uses the GlobalCircuitBreakerManager.
        """
        self.failure_threshold = config.failure_threshold
        self.recovery_timeout = config.recovery_timeout
        self.half_open_attempts = config.half_open_attempts
        self.failure_statuses = config.failure_statuses
        self.failure_exceptions = config.failure_exceptions
        self.scope = config.scope
        self.excluded_paths = config.excluded_paths
        self.client_id = client_id
        self._excluded_patterns = [
            re.compile(pattern) for pattern in self.excluded_paths
        ]

        # Use the provided manager or default to the global one
        self._circuit_breaker_manager = manager or GlobalCircuitBreakerManager()

    async def process_request(self, context: RequestContext) -> RequestContext:
        """Check circuit breaker state and potentially fail fast."""
        # Skip for excluded paths
        if self._is_excluded(context.request.url_str):
            return context

        # Get the appropriate circuit breaker
        breaker = await self._get_breaker(context)

        # Check if request should be allowed
        if not await breaker.allow_request():
            # Circuit is open, fail fast
            host = context.request.url.host if self.scope == "host" else "client"

            # Get detailed information for better error message
            simple_request = SimpleRequest(
                method=context.request.method, url=context.request.url
            )

            # Create an improved error message with more context
            error_message = (
                f"Circuit breaker is open for {host} - "
                f"Too many failures detected. "
                f"Request rejected to prevent cascading failures. "
                f"Circuit will attempt recovery after {self.recovery_timeout}s."
            )

            error = CircuitBreakerError(
                message=error_message,
                request=simple_request,
                details={
                    "scope": self.scope,
                    "target": host,
                    "failure_threshold": self.failure_threshold,
                    "recovery_timeout": self.recovery_timeout,
                    "half_open_attempts": self.half_open_attempts,
                },
            )
            context.error = error

            # Log circuit breaker event
            http_logging.log_middleware_event(
                context.request_id,
                "CircuitBreakerMiddleware",
                "circuit_breaker",
                {"state": "open", "host": host},
            )

            # Record metric
            if context.metrics_collector:
                await context.metrics_collector.record_middleware_metric(
                    MetricKeys.CIRCUIT_OPENED
                )

            # Raise the error to stop processing and signal the open circuit
            raise context.error

        return context

    async def process_response(self, context: RequestContext) -> RequestContext:
        """
        Record success or failure based on response.

        This method examines the response status code and determines if it should
        be considered a failure according to the configured failure status codes.
        If a failure is detected, it records it in the circuit breaker, potentially
        causing the circuit to open if the failure threshold is reached.
        """
        # Skip for excluded paths
        if self._is_excluded(context.request.url_str):
            logger.debug(
                f"[{context.request_id}] Path excluded from circuit breaking: {context.request.url_str}"
            )
            return context

        # Skip if there's no response or already an error
        if not context.response or context.error:
            logger.debug(
                f"[{context.request_id}] No response or error already exists, skipping CB processing"
            )
            return context

        # Get the appropriate circuit breaker
        breaker = await self._get_breaker(context)

        host = context.request.url.host if self.scope == "host" else "client"
        status_code = context.response.status_code

        # Check for failure based on status code
        if status_code in self.failure_statuses:
            await breaker.record_failure()
            logger.warning(
                f"[{context.request_id}] Circuit breaker failure recorded for {host}: status {status_code}"
            )

            # Record metric if available
            if context.metrics_collector:
                await context.metrics_collector.record_middleware_metric(
                    MetricKeys.CIRCUIT_FAILURES
                )
        else:
            # If successful status code (2xx), record success
            if 200 <= status_code < 300:
                await breaker.record_success()
                logger.debug(
                    f"[{context.request_id}] Circuit breaker success recorded for {host}"
                )

        return context

    async def process_exception(self, context: RequestContext) -> RequestContext:
        """
        Record failure based on exception type.

        This method examines any exception that occurred during the request and
        determines if it should be considered a failure according to the configured
        failure exception types. If a failure is detected, it records it in the
        circuit breaker, potentially causing the circuit to open if the failure
        threshold is reached.
        """
        # Skip if no error
        if not context.error:
            return context

        # Skip for excluded paths
        if self._is_excluded(context.request.url_str):
            logger.debug(
                f"[{context.request_id}] Path excluded from circuit breaking: {context.request.url_str}"
            )
            return context

        # Get the appropriate circuit breaker
        breaker = await self._get_breaker(context)
        host = context.request.url.host if self.scope == "host" else "client"

        # Get the error
        error = context.error
        is_failure = False
        failure_reason = None

        # Check if error is a failure type
        for exc_type in self.failure_exceptions:
            if isinstance(error, exc_type):
                is_failure = True
                failure_reason = f"exception type {exc_type.__name__}"
                break

        # Also check HTTP errors with failure status codes
        if (
            not is_failure
            and isinstance(error, HTTPError)
            and error.status_code in self.failure_statuses
        ):
            is_failure = True
            failure_reason = f"HTTP status {error.status_code}"

        if is_failure:
            await breaker.record_failure()
            logger.warning(
                f"[{context.request_id}] Circuit breaker failure recorded for {host}: "
                f"{type(error).__name__} ({failure_reason})"
            )

            # Record metric if available
            if context.metrics_collector:
                await context.metrics_collector.record_middleware_metric(
                    MetricKeys.CIRCUIT_FAILURES
                )
        else:
            logger.debug(
                f"[{context.request_id}] Exception not considered a circuit breaker failure: "
                f"{type(error).__name__}"
            )

        return context

    async def _get_breaker(self, context: RequestContext) -> CircuitBreaker:
        """Get the appropriate circuit breaker based on scope."""
        if self.scope == "host":
            host = context.request.url.host or ""
            return await self._circuit_breaker_manager.get_host_breaker(
                self.client_id,
                host,
                self.failure_threshold,
                self.recovery_timeout,
                self.half_open_attempts,
            )
        else:
            return await self._circuit_breaker_manager.get_client_breaker(
                self.client_id,
                self.failure_threshold,
                self.recovery_timeout,
                self.half_open_attempts,
            )

    def _is_excluded(self, url: str) -> bool:
        """
        Check if a URL is excluded from circuit breaking.

        This method determines if a URL should be excluded from circuit breaker
        monitoring based on the configured exclusion patterns. Excluded URLs
        will neither contribute to failure counts nor be blocked when the circuit
        is open.

        Args:
            url: The URL string to check against exclusion patterns

        Returns:
            True if the URL should be excluded, False otherwise
        """
        # If no exclusion patterns, nothing is excluded
        if not self._excluded_patterns:
            return False

        # Check each pattern
        for pattern in self._excluded_patterns:
            if pattern.search(url):
                return True

        return False
