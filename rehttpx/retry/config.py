from dataclasses import dataclass, field
from typing import List, Optional, Callable, Literal

from .backoff import BackOff
from .backoff.config import ExponentialBackOffConfig, BackoffConfig
from .backoff.factory import from_config


@dataclass
class RetryConfig:
    """
    Configuration for request retry behavior.

    This class configures the retry middleware which automatically retries failed
    HTTP requests based on configurable policies. It's designed to handle transient
    failures like network issues, server errors, and rate limiting with intelligent
    retry logic.

    Attributes:
        max_retries: Maximum number of retry attempts (0 disables retries).
            Minimum value: 0
            Recommended range: 1-5
            Examples: 3, 5, 0
            Note: Set to 0 to disable retries. Values above 5 are rarely useful and may
            overload servers.

        retry_methods: HTTP methods that are safe to retry.
            Valid values: GET, HEAD, OPTIONS, DELETE, PUT, POST, PATCH
            Recommended values: GET, HEAD, OPTIONS
            Examples: ["GET", "HEAD", "OPTIONS"], ["GET", "HEAD", "OPTIONS", "DELETE", "PUT"]
            Note: Only retry idempotent methods by default. DELETE/PUT/POST/PATCH may
            cause side effects if retried.

        retry_exceptions: Exception types that should trigger a retry.
            Note: Common network-related exceptions are added by default, but can be
            customized here.

        backoff_factor: Base delay factor for exponential backoff (in seconds).
            Minimum value: 0
            Recommended range: 0.1-1.0
            Examples: 0.3, 0.5, 1.0
            Note: Delay formula: {backoff_factor} * (2 ** {retry_number}). Higher values
            mean longer waits between retries.

        max_backoff: Maximum delay for exponential backoff (in seconds).
            Minimum value: 0
            Recommended range: 30.0-120.0
            Examples: 30.0, 60.0, 120.0
            Note: Caps exponential backoff to prevent excessively long delays.

        jitter_ratio: Maximum random fractional jitter to add to backoff.
            Minimum value: 0
            Maximum value: 1.0
            Recommended range: 0.1-0.3
            Examples: 0.1, 0.2, 0.5
            Note: Adds randomness to backoff to prevent request thundering herd.
            0.1 means ±10% variation.

        respect_retry_after_header: Whether to respect Retry-After headers.
            Examples: True, False
            Note: When True, the retry delay will be taken from the Retry-After header if present.

        use_per_attempt_timeout: Whether to use different timeouts for retried attempts.
            Examples: True, False
            Note: When True, retries will use a shorter timeout calculated from
            per_attempt_timeout_factor.

        per_attempt_timeout_factor: Factor to multiply the timeout by for each retry attempt.
            Minimum value: 0.1
            Maximum value: 1.0
            Recommended range: 0.5-0.9
            Examples: 0.8, 0.5
            Note: Only used when use_per_attempt_timeout=True. 0.8 means retry with
            80% of the original timeout.

    Examples:
        Basic retry configuration with default values:
        ```python
        retry_config = RetryConfig()  # 3 retries with default settings
        ```

        Disable retries:
        ```python
        retry_config = RetryConfig(max_retries=0)
        ```

        Custom retry configuration for aggressive retrying:
        ```python
        from rehttpx.errors import HttpConnectionError, RequestTimeoutError

        retry_config = RetryConfig(
            max_retries=5,                              # Try up to 5 times
            retry_statuses=[429, 500, 502, 503, 504],   # Server errors and rate limits
            retry_methods=["GET", "HEAD", "OPTIONS"],   # Only retry idempotent methods
            retry_exceptions=[                          # Network-related exceptions
                HttpConnectionError,
                RequestTimeoutError
            ],
            backoff_factor=0.5,                         # Start with 0.5s delays, then exponential
            max_backoff=60.0,                           # Cap backoff at 60 seconds
            jitter_ratio=0.2                            # Add up to 20% random jitter
        )
        ```

        Configuration with custom timeouts for retries:
        ```python
        retry_config = RetryConfig(
            max_retries=3,
            use_per_attempt_timeout=True,               # Use shorter timeouts for retries
            per_attempt_timeout_factor=0.6              # Each retry gets 60% of original timeout
        )
        ```
    """

    max_retries: int = field(default=3)
    retry_on: Optional[Callable[[Exception], bool]] = field(default=None)
    respect_retry_after_header: bool = field(default=True)
    retry_methods: List[str] | Literal["all"] = field(default="all")
    backoff: BackOff | BackoffConfig = field(default_factory=ExponentialBackOffConfig)

    def __post_init__(self):
        """Validate configuration values after initialization."""
        # Validate minimum values
        if self.max_retries < 0:
            raise ValueError(
                f"max_retries must be non-negative, got {self.max_retries}"
            )
        # Standardize method names to uppercase
        self.retry_methods = [method.upper() for method in self.retry_methods]

    def get_backoff(self) -> BackOff:
        if isinstance(self.backoff, BackOff):
            return self.backoff
        return from_config(self.backoff)
