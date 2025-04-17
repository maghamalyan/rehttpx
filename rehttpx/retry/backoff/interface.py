from typing import runtime_checkable, Protocol


@runtime_checkable
class BackOff(Protocol):
    """
    Protocol for backoff strategies.
    """

    def next_delay(self, attempt: int) -> float:
        """
        Calculate and return the delay in seconds for the given attempt number.
        """
        ...
