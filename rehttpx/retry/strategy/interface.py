"""Retry strategy protocol and result types.

This module defines the :class:`RetryStrategy` protocol that all retry
strategy implementations must follow, along with supporting types for
retry decision results. The protocol provides a consistent interface
for retry decision-making and delay calculation.
"""

from dataclasses import dataclass
from typing import runtime_checkable, Protocol

from rehttpx.response import Response


@dataclass
class ShouldRetryResult:
    """Result container for retry decision evaluation.

    This class encapsulates the result of a retry decision, including
    whether the request should be retried and whether maximum attempts
    have been reached. It provides a boolean interface for convenience.

    Attributes:
        should_retry: Whether the request should be retried
        max_attempts_reached: Whether maximum retry attempts have been reached

    Usage:
        >>> result = ShouldRetryResult(should_retry=True, max_attempts_reached=False)
        >>> if result:  # Uses __bool__ method
        ...     print("Should retry")
    """

    should_retry: bool
    max_attempts_reached: bool

    def __bool__(self):
        return self.should_retry


@runtime_checkable
class RetryStrategy(Protocol):
    """Protocol for retry decision-making strategies.

    This protocol defines the interface that all retry strategies must
    implement to integrate with the Rehttpx retry system. Implementations
    should provide logic for determining when requests should be retried
    and how long to wait between attempts.

    The protocol supports:
    * Attempt-based retry decisions with configurable limits
    * Exception-based retry evaluation for network failures
    * Response-based retry evaluation for HTTP errors
    * Flexible delay calculation with backoff strategies

    Implementations should consider:
    * Maximum retry limits to prevent infinite loops
    * Idempotent method safety (avoid retrying mutations)
    * Server-provided timing hints (Retry-After headers)
    * Exponential backoff with jitter to prevent thundering herds
    """

    def should_retry(
        self,
        attempt: int,
        exception: Exception | None = None,
        response: Response | None = None,
    ) -> ShouldRetryResult:
        """Determine whether a request should be retried.

        This method evaluates the current attempt, any exception that occurred,
        and the response (if available) to decide whether the request should
        be retried. The decision should consider retry limits, method safety,
        and the nature of the failure.

        Args:
            attempt: Current attempt number (1-based)
            exception: Exception that caused the failure, if any
            response: HTTP response received, if any

        Returns:
            ShouldRetryResult indicating retry decision and attempt status
        """
        ...

    def get_delay(
        self,
        attempt: int,
        exception: Exception | None = None,
        response: Response | None = None,
    ) -> float:
        """Calculate delay before the next retry attempt.

        This method calculates how long to wait before the next retry
        attempt. The delay should typically increase with attempt number
        (exponential backoff) and may include jitter to prevent synchronized
        retry storms.

        Args:
            attempt: Current attempt number (1-based)
            exception: Exception that caused the failure, if any
            response: HTTP response received, if any

        Returns:
            Delay in seconds before the next retry attempt
        """
        ...
