from dataclasses import dataclass
from typing import runtime_checkable, Protocol

from ...client.response import Response


@dataclass
class ShouldRetryResult:
    """
    Result for should_retry method.
    """

    should_retry: bool
    max_attempts_reached: bool

    def __bool__(self):
        return self.should_retry


@runtime_checkable
class RetryStrategy(Protocol):
    """
    Protocol for retry strategies.
    """

    def should_retry(
        self,
        attempt: int,
        exception: Exception | None = None,
        response: Response | None = None,
    ) -> ShouldRetryResult:
        """
        Decide whether a retry should be attempted for the given attempt/exception/response.
        """
        ...

    def get_delay(
        self,
        attempt: int,
        exception: Exception | None = None,
        response: Response | None = None,
    ) -> float:
        """
        Return the delay in seconds before the next retry attempt.
        """
        ...
