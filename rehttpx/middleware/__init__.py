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
from .interface import CallableMiddleware, LifecycleMiddleware, Middleware
from .chain import MiddlewareChain


__all__ = [
    "RequestContext",
    "CallableMiddleware",
    "LifecycleMiddleware",
    "Middleware",
    "MiddlewareChain",
]
