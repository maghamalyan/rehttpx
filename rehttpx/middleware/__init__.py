"""
Middleware components for request/response processing.

This module provides the middleware architecture for the rehttpx client,
allowing customization of request/response processing. Middleware components
can intercept requests before they are sent, modify responses after they
are received, and handle exceptions during processing.

The middleware system includes components for:
- Response caching
- Circuit breaking for fault tolerance
- Request rate limiting
- Metrics collection
- Automatic retries with backoff

Middleware components are executed in a chain, with each component having
the opportunity to process requests and responses. The chain order is
defined by DEFAULT_MIDDLEWARE_CHAIN, which specifies the standard order
for the built-in middleware components.
"""

from .context import RequestContext
from .base import Middleware
from .cache import CacheMiddleware
from .circuit_breaker import CircuitBreakerMiddleware
from .metrics import MetricsMiddleware
from .rate_limit import RateLimitMiddleware
from .retry import RetryMiddleware

# Default middleware chain order (from outermost to innermost)
DEFAULT_MIDDLEWARE_CHAIN = [
    MetricsMiddleware,  # Always first to wrap everything
    CacheMiddleware,  # Early check to short-circuit if cached
    CircuitBreakerMiddleware,  # Check circuit breaker before rate limiting
    RateLimitMiddleware,  # Apply rate limiting
    RetryMiddleware,  # Handle retries last, just around the actual HTTP call
]

__all__ = [
    "RequestContext",
    "Middleware",
    "MetricsMiddleware",
    "RetryMiddleware",
    "CacheMiddleware",
    "RateLimitMiddleware",
    "CircuitBreakerMiddleware",
    "DEFAULT_MIDDLEWARE_CHAIN",
]
