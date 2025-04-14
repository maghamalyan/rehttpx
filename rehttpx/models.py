"""
Core data models for the rehttpx library.

This module defines the primary data structures used throughout the library:
- Request: Internal representation of an outgoing HTTP request
- Response: Internal representation of a received HTTP response
- RequestContext: Container for request state that's passed through middleware
- RequestMetrics: Collection of metrics gathered during request processing
- Result: Standard return type that encapsulates the outcome of a client request

All models use Pydantic for validation and serialization/deserialization support.
The models provide properties and methods for common operations while ensuring
type safety and consistent behavior.
"""

import time
from typing import Dict, Optional

from pydantic import BaseModel, Field


class RequestMetrics(BaseModel):
    """Metrics collected during a single HTTP request lifecycle.

    This class tracks performance metrics and events that occur during the
    processing of an HTTP request, including timings, retries, redirects,
    and middleware-specific information.

    Attributes:
        request_start_time: Timestamp when the request started (monotonic time)
        total_duration_ms: Total time taken for the complete request in milliseconds
        middleware_timings_ms: Time spent in each middleware component in milliseconds
        retry_attempts: Number of retry attempts made for this request
        redirect_count: Number of redirects followed during this request
        was_cached: Whether the response was served from cache
        was_rate_limited: Whether the request was affected by rate limiting
        circuit_breaker_opened: Whether a circuit breaker prevented the request

    Examples:
        Basic usage to track request duration:
        ```python
        metrics = RequestMetrics()
        # ... process request ...
        metrics.total_duration_ms = (time.monotonic() - metrics.request_start_time) * 1000
        ```

        Recording middleware timing:
        ```python
        metrics = RequestMetrics()
        start_time = time.monotonic()
        # ... execute middleware ...
        elapsed_ms = (time.monotonic() - start_time) * 1000
        metrics.middleware_timings_ms["cache_middleware"] = elapsed_ms
        ```

        Analyzing request metrics:
        ```python
        if metrics.retry_attempts > 0:
            print(f"Request was retried {metrics.retry_attempts} times")

        if metrics.was_cached:
            print("Response was served from cache")

        print(f"Total request time: {metrics.total_duration_ms:.2f}ms")
        ```
    """

    request_start_time: float = Field(
        default_factory=time.monotonic,
        description="Timestamp when the request started (monotonic time)",
    )
    total_duration_ms: Optional[float] = Field(
        default=None,
        description="Total time taken for the complete request in milliseconds",
        ge=0,
    )
    middleware_timings_ms: Dict[str, float] = Field(
        default_factory=dict,
        description="Time spent in each middleware component in milliseconds",
    )

    retry_attempts: int = Field(
        default=0, description="Number of retry attempts made for this request", ge=0
    )
    redirect_count: int = Field(
        default=0, description="Number of redirects followed during this request", ge=0
    )
    was_cached: bool = Field(
        default=False, description="Whether the response was served from cache"
    )
    was_rate_limited: bool = Field(
        default=False, description="Whether the request was affected by rate limiting"
    )
    circuit_breaker_opened: bool = Field(
        default=False, description="Whether a circuit breaker prevented the request"
    )
