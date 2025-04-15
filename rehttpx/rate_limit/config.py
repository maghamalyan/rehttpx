from dataclasses import dataclass, field
from typing import Literal


@dataclass
class RateLimitConfig:
    """
    Configuration for client-side rate limiting.

    This class configures the rate limit middleware, which helps prevent overwhelming
    backend services by limiting the number of requests sent in a given time period.
    Rate limiting can be applied per client instance or per host.

    Attributes:
        enabled: Whether rate limiting is enabled.
            Default: True
            Examples: True, False
            Note: Master switch for rate limiting. Set to False to disable all rate limiting.

        calls_per_second: Maximum number of requests per second.
            Default: 10.0
            Minimum value: 0.1
            Recommended range: 0.5-20.0
            Examples: 10.0, 5.0, 1.0, 0.5
            Note: Controls request rate. Values < 1 mean less than one call per second
            (e.g., 0.5 = one call every 2 seconds). Set based on API limits.

        max_burst: Maximum number of requests allowed in a burst.
            Default: 20
            Minimum value: 1
            Recommended range: 5-50
            Examples: 20, 30, 50
            Note: Allows occasional bursts above the rate limit. Higher values allow
            more bursts but may exceed API rate limits.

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

    enabled: bool = field(default=True)
    calls_per_second: float = field(default=10.0)
    max_burst: int = field(default=20)
    scope: Literal["client", "host"] = field(default="client")
    raise_on_limit: bool = field(default=False)

    def __post_init__(self):
        """Validate configuration values after initialization."""
        # Validate calls_per_second
        if self.calls_per_second <= 0:
            raise ValueError(
                f"calls_per_second must be positive, got {self.calls_per_second}"
            )

        # Validate max_burst
        if self.max_burst < 1:
            raise ValueError(f"max_burst must be at least 1, got {self.max_burst}")

        # Validate scope
        if self.scope not in ["client", "host"]:
            raise ValueError(f"scope must be 'client' or 'host', got {self.scope}")
