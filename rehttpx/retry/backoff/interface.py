"""Backoff algorithm protocol definition.

This module defines the :class:`BackOff` protocol that all backoff
algorithm implementations must follow. The protocol provides a consistent
interface for calculating retry delays based on attempt numbers.
"""

from typing import runtime_checkable, Protocol


@runtime_checkable
class BackOff(Protocol):
    """Protocol for backoff delay calculation algorithms.

    This protocol defines the interface that all backoff implementations
    must follow to integrate with the Rehttpx retry system. Implementations
    should provide delay calculation logic that typically increases with
    attempt number to reduce load on failing services.

    Common backoff strategies include:
    * Fixed delay - Constant delay between attempts
    * Linear backoff - Delay increases linearly with attempts
    * Exponential backoff - Delay increases exponentially with attempts
    * Exponential with jitter - Adds randomization to prevent thundering herds

    Implementations should consider:
    * Maximum delay caps to prevent excessively long waits
    * Jitter injection to distribute retry attempts over time
    * Server load characteristics and expected recovery times
    """

    def next_delay(self, attempt: int) -> float:
        """Calculate the delay before the next retry attempt.

        This method calculates how long to wait before the next retry
        attempt based on the attempt number. The delay should typically
        increase with attempt number to give failing services time to recover.

        Args:
            attempt: Current attempt number (1-based, where 1 is first retry)

        Returns:
            Delay in seconds before the next retry attempt

        Example:
            >>> backoff = ExponentialBackOff(base_delay=1.0, max_delay=60.0)
            >>> backoff.next_delay(1)  # First retry
            1.0
            >>> backoff.next_delay(3)  # Third retry
            4.0
        """
        ...
