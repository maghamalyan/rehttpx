from dataclasses import dataclass

from .state import limiter_state
from .bucket_state import TokenBucketState
from ...state import ScopedState


@dataclass
class TokenBucketConfig:
    calls_per_second: float = 10.0
    max_burst: int = 20

    state: ScopedState[TokenBucketState] = limiter_state

    def __post_init__(self):
        if self.calls_per_second <= 0:
            raise ValueError("Rate must be positive")
        if self.max_burst <= 0:
            raise ValueError("Max tokens must be positive")
