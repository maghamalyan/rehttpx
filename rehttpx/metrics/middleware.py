"""
Metrics collection middleware using the LifecycleMiddleware protocol.

This module provides middleware for collecting and recording metrics about
HTTP requests, responses, and errors. It tracks various aspects of request
processing including:

- Request timing (total duration, middleware-specific durations)
- Response status codes and their frequencies
- Error rates and types
- Cache hit/miss rates
- Retry attempts
- Circuit breaker triggers
- Rate limit events

The metrics middleware is typically the first in the middleware chain to wrap
all other middleware components. This allows it to measure the full request
lifecycle and collect metrics from all other middleware components.
"""

import time
from typing import Any, Awaitable, Callable, Dict

from ..middleware.interface import LifecycleMiddleware
from ..middleware.context import RequestContext
from ..config import MetricsConfig
from ..metrics import MetricsCollector


class MetricsMiddleware(LifecycleMiddleware):
    """Callable middleware for collecting request metrics.
    
    This middleware implements the LifecycleMiddleware protocol for metrics collection.
    It tracks request timing, counts, status codes and errors, delegating to a
    MetricsCollector for centralized metrics recording.
    
    Features:
    - Calculates request duration
    - Records response status codes
    - Tracks error types
    - Collects middleware-specific metrics
    - Supports disabling via configuration
    """

    def __init__(self, config: MetricsConfig, metrics_collector: MetricsCollector):
        """Initialize the metrics middleware.

        Args:
            config: Metrics configuration settings
            metrics_collector: Collector for recording and aggregating metrics
        """
        self.config = config
        self.metrics_collector = metrics_collector
        self.enabled = config.enabled

    async def initialize(self, config: Dict[str, Any]) -> None:
        """Initialize the middleware with configuration settings.
        
        This method performs any necessary setup for the metrics collector.
        
        Args:
            config: Dictionary containing configuration settings
        """
        # Initialize metrics collector if it has an initialize method
        if hasattr(self.metrics_collector, "initialize"):
            await self.metrics_collector.initialize()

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
        if not self.enabled:
            return await call_next(context)

        # Make metrics collector available to client and other middleware
        context.metrics_collector = self.metrics_collector

        # Reset current request metrics directly with a single lock acquisition
        async with self.metrics_collector._lock:
            self.metrics_collector._current_request_metrics = {
                "retry_attempts": 0,
                "redirect_count": 0,
                "was_cached": False,
                "was_rate_limited": False,
                "circuit_breaker_opened": False,
            }

        # Call the next middleware
        try:
            context = await call_next(context)
            
            # Process successful response
            # Calculate elapsed time
            end_time = time.monotonic()
            elapsed_ms = (end_time - context.start_time) * 1000
            context.metrics.total_duration_ms = elapsed_ms

            # Gather metrics data to avoid multiple lock acquisitions
            status_code = context.response.status_code if context.response else None
            error_name = context.error.__class__.__name__ if context.error else None
            duration = context.metrics.total_duration_ms or 0

            # Use a single lock acquisition to update all metrics
            async with self.metrics_collector._lock:
                # Record status code, duration, and error counters
                if status_code is not None:
                    self.metrics_collector._total_requests += 1
                    self.metrics_collector._status_counters[status_code] += 1
                    if 200 <= status_code < 300:
                        self.metrics_collector._successful_requests += 1

                    self.metrics_collector._request_durations.append(duration)

                    if error_name:
                        self.metrics_collector._error_counters[error_name] += 1

                # Copy current request metrics to context
                context.metrics.retry_attempts = (
                    self.metrics_collector._current_request_metrics["retry_attempts"]
                )
                context.metrics.redirect_count = (
                    self.metrics_collector._current_request_metrics["redirect_count"]
                )
                context.metrics.was_cached = (
                    self.metrics_collector._current_request_metrics["was_cached"]
                )
                context.metrics.was_rate_limited = (
                    self.metrics_collector._current_request_metrics["was_rate_limited"]
                )
                context.metrics.circuit_breaker_opened = (
                    self.metrics_collector._current_request_metrics[
                        "circuit_breaker_opened"
                    ]
                )
                
        except Exception as e:
            # Store error in context
            context.error = e
            
            # Calculate elapsed time
            end_time = time.monotonic()
            elapsed_ms = (end_time - context.start_time) * 1000
            context.metrics.total_duration_ms = elapsed_ms

            # Gather metrics data to avoid multiple lock acquisitions
            error_name = context.error.__class__.__name__ if context.error else None
            duration = context.metrics.total_duration_ms or 0

            # Use a single lock acquisition to update all metrics
            async with self.metrics_collector._lock:
                # Record error metrics
                if error_name:
                    self.metrics_collector._total_requests += 1
                    self.metrics_collector._request_durations.append(duration)
                    self.metrics_collector._error_counters[error_name] += 1

                # Copy current request metrics to context
                context.metrics.retry_attempts = (
                    self.metrics_collector._current_request_metrics["retry_attempts"]
                )
                context.metrics.redirect_count = (
                    self.metrics_collector._current_request_metrics["redirect_count"]
                )
                context.metrics.was_cached = (
                    self.metrics_collector._current_request_metrics["was_cached"]
                )
                context.metrics.was_rate_limited = (
                    self.metrics_collector._current_request_metrics["was_rate_limited"]
                )
                context.metrics.circuit_breaker_opened = (
                    self.metrics_collector._current_request_metrics[
                        "circuit_breaker_opened"
                    ]
                )
            
            # Re-raise the error
            raise
            
        return context

    async def shutdown(self) -> None:
        """Clean up resources used by the middleware.
        
        This method closes any connections or resources associated with the
        metrics collector.
        """
        # Clean up metrics collector
        if hasattr(self.metrics_collector, "close"):
            await self.metrics_collector.close()