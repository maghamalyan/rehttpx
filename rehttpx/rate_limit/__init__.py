"""Client-side rate limiting for HTTP requests.

This package provides sophisticated rate limiting capabilities to prevent
overwhelming target services and comply with API quotas. Built on the proven
token bucket algorithm, it offers flexible scoping and precise control.

Key Features
------------
* **Token bucket algorithm** - Smooth rate limiting with burst capacity
* **Flexible scoping** - Per-client or per-host rate limiting
* **Async-safe** - Thread-safe implementation for concurrent requests
* **Configurable behavior** - Wait or fail when limits are exceeded
* **Metrics integration** - Built-in telemetry and monitoring

Quick Start
-----------
Basic rate limiting with ReClient::

    >>> from rehttpx import ReClient
    >>> from rehttpx.rate_limit import RateLimitConfig
    >>>
    >>> config = RateLimitConfig(
    ...     calls_per_second=10.0,  # 10 requests per second
    ...     max_burst=20            # Allow bursts up to 20 requests
    ... )
    >>>
    >>> async with ReClient(rate_limit=config) as client:
    ...     # Requests are automatically rate limited
    ...     response = await client.get("https://api.example.com")

Per-host rate limiting::

    >>> config = RateLimitConfig(
    ...     calls_per_second=5.0,
    ...     scope="host",           # Separate limits per host
    ...     raise_on_limit=True     # Fail fast instead of waiting
    ... )
    >>>
    >>> async with ReClient(rate_limit=config) as client:
    ...     # Different hosts have independent rate limits
    ...     await client.get("https://api1.example.com")  # Limited separately
    ...     await client.get("https://api2.example.com")  # from this one

Custom middleware usage::

    >>> from rehttpx.rate_limit import RateLimitMiddleware
    >>> from rehttpx.middleware import MiddlewareChain
    >>>
    >>> middleware = RateLimitMiddleware(config)
    >>> chain = MiddlewareChain()
    >>> await chain.use(middleware)
    >>>
    >>> async with ReClient(middleware=chain) as client:
    ...     response = await client.get("https://api.example.com")

Components
----------
* :class:`RateLimitConfig` - Configuration for rate limiting behavior
* :class:`RateLimitMiddleware` - Middleware component for request interception
* :class:`TokenBucketLimiter` - Core token bucket algorithm implementation
* :class:`RateLimiter` - Protocol for custom rate limiting strategies

"""

from .limiter.interface import RateLimiter
from .config import RateLimitConfig
from .limiter.token_bucket import TokenBucketLimiter
from .middleware import RateLimitMiddleware

__all__ = [
    "RateLimiter",
    "RateLimitConfig",
    "TokenBucketLimiter",
    "RateLimitMiddleware",
]
