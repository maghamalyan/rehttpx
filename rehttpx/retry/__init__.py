"""Intelligent request retry system for handling transient failures.

This package provides sophisticated retry capabilities for HTTP requests,
designed to handle transient network failures, server errors, and rate
limiting with configurable policies and intelligent backoff strategies.

Key Features
------------
* **Configurable retry policies** - Control which methods, status codes, and exceptions trigger retries
* **Exponential backoff with jitter** - Prevents thundering herd problems
* **Retry-After header support** - Respects server-provided retry timing
* **Flexible retry strategies** - Pluggable decision-making and backoff algorithms
* **Comprehensive telemetry** - Built-in metrics and structured logging
* **Safe by default** - Only retries idempotent methods unless configured otherwise

Quick Start
-----------
Basic retry configuration with ReClient::

    >>> from rehttpx import ReClient
    >>> from rehttpx.retry import RetryConfig
    >>>
    >>> config = RetryConfig(
    ...     max_retries=3,              # Up to 3 retry attempts
    ...     backoff_factor=0.5,         # 0.5s base delay
    ...     max_backoff=30.0            # Cap at 30s delay
    ... )
    >>>
    >>> async with ReClient(retry=config) as client:
    ...     # Requests are automatically retried on transient failures
    ...     response = await client.get("https://api.example.com")

Aggressive retry for critical requests::

    >>> config = RetryConfig(
    ...     max_retries=5,
    ...     retry_methods=["GET", "POST", "PUT"],  # Include non-idempotent methods
    ...     retry_status_codes=[429, 502, 503, 504],
    ...     backoff_factor=1.0,
    ...     max_backoff=120.0
    ... )

Conservative retry for safe operations only::

    >>> config = RetryConfig(
    ...     max_retries=2,
    ...     retry_methods=["GET", "HEAD", "OPTIONS"],  # Safe methods only
    ...     backoff_factor=0.3,
    ...     respect_retry_after=True    # Honor server retry timing
    ... )

Custom middleware usage::

    >>> from rehttpx.retry import RetryMiddleware
    >>> from rehttpx.middleware import MiddlewareChain
    >>>
    >>> middleware = RetryMiddleware(config)
    >>> chain = MiddlewareChain()
    >>> await chain.use(middleware)
    >>>
    >>> async with ReClient(middleware=chain) as client:
    ...     response = await client.get("https://api.example.com")

Architecture
------------
The retry system is built on a pluggable architecture:

* **RetryConfig** - High-level configuration for common retry scenarios
* **RetryStrategy** - Protocol for custom retry decision logic
* **BackOff** - Protocol for custom delay calculation algorithms
* **RetryMiddleware** - Middleware component that orchestrates retries

This design allows for easy customization while providing sensible defaults
for most use cases. The system integrates seamlessly with Rehttpx's telemetry
and logging infrastructure for comprehensive observability.

Components
----------
* :class:`RetryConfig` - Configuration for retry behavior and policies
* :class:`RetryMiddleware` - Middleware component for request retry logic
* :class:`RetryStrategy` - Protocol for custom retry decision strategies
* :class:`BackOff` - Protocol for custom backoff delay algorithms
"""

from .config import RetryConfig
from .middleware import RetryMiddleware
from .strategy import RetryStrategy
from .backoff import BackOff

__all__ = [
    "RetryConfig",
    "RetryMiddleware",
    "RetryStrategy",
    "BackOff",
]
