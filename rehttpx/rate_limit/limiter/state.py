from .bucket_state import TokenBucketState
from ...state import ScopedState


limiter_state: ScopedState[TokenBucketState] = ScopedState()
