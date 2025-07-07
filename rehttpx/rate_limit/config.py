"""Rate limiting configuration for client-side request control.

This module provides the :class:`RateLimitConfig` class for configuring
rate limiting behavior in Rehttpx clients. The configuration supports
both global and per-host rate limiting with flexible token bucket parameters.
"""

from dataclasses import dataclass, field

from .limiter import RateLimiter
from .limiter.config import TokenBucketConfig
from .limiter.token_bucket import TokenBucketLimiter
from ..state.manager import StateScopeType


@dataclass
class RateLimitConfig:
    """Configuration for client-side rate limiting using token bucket algorithm.

    This class configures the rate limit middleware to prevent overwhelming
    backend services by controlling request frequency. Rate limiting can be
    applied globally per client or separately per destination host.

    The token bucket algorithm allows for smooth rate limiting with burst
    capacity - requests consume tokens from a bucket that refills at a
    steady rate, allowing occasional bursts while maintaining average limits.

    Attributes:
        scope: Determines rate limiting scope - "client" for global limits
               or "host" for per-destination limits. Default: "client"
        raise_on_limit: If True, raises TokenBucketError when rate limit
                       is exceeded. If False, waits for tokens. Default: False

    Examples:
        Basic rate limiting (10 req/s with burst capacity)::

            >>> config = RateLimitConfig(
            ...     calls_per_second=10.0,
            ...     max_burst=20
            ... )

        Strict API compliance (fail fast on limits)::

            >>> config = RateLimitConfig(
            ...     calls_per_second=2.0,
            ...     max_burst=5,
            ...     raise_on_limit=True
            ... )

        Per-host rate limiting::

            >>> config = RateLimitConfig(
            ...     calls_per_second=5.0,
            ...     scope="host",
            ...     raise_on_limit=True
            ... )

    """

    limiter: RateLimiter | TokenBucketConfig = field(default_factory=TokenBucketConfig)
    scope: StateScopeType = field(default=StateScopeType.HOST)
    raise_on_limit: bool = field(default=False)

    def get_limiter(self) -> RateLimiter:
        if isinstance(self.limiter, RateLimiter):
            return self.limiter
        return TokenBucketLimiter(self.limiter)
