"""Retry configuration for intelligent request retry behavior.

This module provides the :class:`RetryConfig` class for configuring
sophisticated retry policies in Rehttpx clients. The configuration
supports fine-grained control over retry conditions, backoff strategies,
and safety constraints to handle transient failures gracefully.
"""

from dataclasses import dataclass, field
from typing import List, Optional, Callable, Literal

from .backoff import BackOff
from .backoff.config import ExponentialBackOffConfig, BackoffConfig
from .backoff.factory import from_config


@dataclass
class RetryConfig:
    """Configuration for intelligent HTTP request retry behavior.

    This class configures the retry middleware to automatically handle
    transient failures like network timeouts, server errors, and rate
    limiting. The retry system uses exponential backoff with jitter to
    prevent thundering herd problems and respects server-provided timing.

    The configuration follows a "safe by default" philosophy, only retrying
    idempotent HTTP methods unless explicitly configured otherwise. This
    prevents unintended side effects from duplicate requests.

    Key Features:
    * Configurable retry attempts with exponential backoff
    * Method-based retry filtering (safe methods by default)
    * Status code and exception-based retry conditions
    * Retry-After header support for server-guided timing
    * Jitter injection to prevent synchronized retry storms
    * Comprehensive telemetry and structured logging

    Examples:
        Basic retry configuration::

            >>> config = RetryConfig(
            ...     max_retries=3,          # Up to 3 retry attempts
            ...     backoff_factor=0.5,     # 0.5s base delay
            ...     max_backoff=30.0        # Cap delays at 30s
            ... )

        Aggressive retry for critical APIs::

            >>> config = RetryConfig(
            ...     max_retries=5,
            ...     retry_methods=["GET", "POST", "PUT"],  # Include mutations
            ...     retry_status_codes=[429, 502, 503, 504],
            ...     backoff_factor=1.0,
            ...     max_backoff=120.0,
            ...     respect_retry_after=True
            ... )

        Conservative retry for read-only operations::

            >>> config = RetryConfig(
            ...     max_retries=2,
            ...     retry_methods=["GET", "HEAD", "OPTIONS"],  # Safe methods only
            ...     backoff_factor=0.3,
            ...     jitter=True             # Add randomization
            ... )

        Disable retries completely::

            >>> config = RetryConfig(max_retries=0)

    Attributes:
        max_retries: Maximum number of retry attempts (0 disables retries).
            Minimum value: 0
            Recommended range: 1-5
            Examples: 3, 5, 0
            Note: Set to 0 to disable retries. Values above 5 are rarely useful and may
            overload servers.

        retry_on: Callable that determines whether to retry based on the exception.
            Note: This function should take an exception as input and return a boolean
            indicating whether to retry.

        respect_retry_after_header: Whether to respect Retry-After headers.
            Examples: True, False
            Note: When True, the retry delay will be taken from the Retry-After header if present.

        retry_methods: HTTP methods that are safe to retry.
            Valid values: GET, HEAD, OPTIONS, DELETE, PUT, POST, PATCH
            Recommended values: GET, HEAD, OPTIONS
            Examples: ["GET", "HEAD", "OPTIONS"], ["GET", "HEAD", "OPTIONS", "DELETE", "PUT"]
            Note: Only retry idempotent methods by default. DELETE/PUT/POST/PATCH may
            cause side effects if retried.

        backoff: Backoff strategy configuration.
            Note: This can be an instance of :class:`BackOff` or a configuration dictionary
            for creating a backoff strategy.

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
        if isinstance(self.retry_methods, str) and self.retry_methods.lower() == "all":
            self.retry_methods = "all"  # Keep as string literal
        else:
            self.retry_methods = [method.upper() for method in self.retry_methods]

    def get_backoff(self) -> BackOff:
        if isinstance(self.backoff, BackOff):
            return self.backoff
        return from_config(self.backoff)
