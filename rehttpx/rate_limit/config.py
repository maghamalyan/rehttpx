from dataclasses import dataclass, field

from .limiter import RateLimiter
from .limiter.config import TokenBucketConfig
from .limiter.token_bucket import TokenBucketLimiter
from ..state.manager import StateScopeType


@dataclass
class RateLimitConfig:
    """
    Configuration for client-side rate limiting.

    This class configures the rate limit middleware, which helps prevent overwhelming
    backend services by limiting the number of requests sent in a given time period.
    Rate limiting can be applied per client instance or per host.

    Attributes:
        scope: Whether to apply limits per client instance or per host.
            Default: "client"
            Valid values: "client", "host"
            Examples: "client", "host"
            Note: 'client' applies a single rate limit to all requests. 'host' applies
            separate limits per destination host.

        raise_on_limit: Whether to raise an exception when rate limit is exceeded instead of waiting.
            Default: False
            Examples: False, True
            Note: When True, TokenBucketError is raised immediately when rate limit is exceeded.
            When False, requests will wait until enough tokens are available.

    Examples:
        Basic rate limiting configuration:
        ```python
        rate_limit_config = RateLimitConfig()  # Default 10 req/s
        ```

        Strict rate limiting for API with low quotas:
        ```python
        rate_limit_config = RateLimitConfig(
            enabled=True,
            calls_per_second=2.0,   # Only 2 requests per second
            max_burst=5             # Allow occasional bursts up to 5 requests
        )
        ```

        Host-based rate limiting with immediate errors:
        ```python
        rate_limit_config = RateLimitConfig(
            calls_per_second=5.0,
            scope="host",           # Apply limits per host rather than globally
            raise_on_limit=True     # Raise an exception immediately rather than waiting
        )
        ```

        Disable rate limiting:
        ```python
        rate_limit_config = RateLimitConfig(enabled=False)
        ```
    """

    limiter: RateLimiter | TokenBucketConfig = field(default_factory=TokenBucketConfig)
    scope: StateScopeType = field(default=StateScopeType.HOST)
    raise_on_limit: bool = field(default=False)

    def get_limiter(self) -> RateLimiter:
        if isinstance(self.limiter, RateLimiter):
            return self.limiter
        return TokenBucketLimiter(self.limiter)
