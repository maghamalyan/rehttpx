"""Rate limiter implementations and interfaces.

This subpackage provides the core rate limiting algorithms and protocols
used by the Rehttpx rate limiting system. The primary implementation is
the token bucket algorithm, which provides smooth rate limiting with
configurable burst capacity.

Components:
* :class:`RateLimiter` - Protocol defining the rate limiter interface
* :class:`TokenBucketLimiter` - Token bucket algorithm implementation
"""

from .interface import RateLimiter
from .token_bucket import TokenBucketLimiter

__all__ = ["RateLimiter", "TokenBucketLimiter"]
