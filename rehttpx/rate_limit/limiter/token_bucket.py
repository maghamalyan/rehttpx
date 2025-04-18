import asyncio
import time

from .bucket_state import TokenBucketState
from ...errors.exceptions import TokenBucketError
from .interface import RateLimiter
from ...state.manager import StateScope, ScopedState
from .config import TokenBucketConfig


class TokenBucketLimiter(RateLimiter):
    """Token bucket algorithm implementation for rate limiting.

    This implementation is asyncio-safe, using a lock to synchronize
    access to the bucket state during refills and token consumption.

    Features:
    - Precise token replenishment based on elapsed time
    - Non-blocking consumption with wait time calculation
    - Thread-safe and asyncio-safe with proper synchronization
    - Prevents resource contention by waiting outside critical sections
    """

    state: ScopedState[TokenBucketState]

    def __init__(self, config: TokenBucketConfig):
        self.state = config.state
        self.rate = float(config.calls_per_second)
        self.max_tokens = config.max_burst
        self.state_factory = lambda: TokenBucketState(self.max_tokens, time.monotonic())

    async def consume(
        self,
        scope: StateScope,
        tokens: int = 1,
        raise_on_limit: bool = False,
    ) -> float:
        if tokens <= 0:
            raise ValueError("Token count must be positive")
        if tokens > self.max_tokens:
            raise ValueError(
                f"Requested tokens ({tokens}) exceed maximum ({self.max_tokens})"
            )

        # Print the debug info for the request
        print(f"Trying to consume {tokens} tokens with raise_on_limit={raise_on_limit}")

        await self.state.ensure_scope(scope, self.state_factory)
        # Attempt to consume tokens within the lock provided by state.get
        async with self.state.get(scope) as state:
            # Before refill
            state.refill(self.rate, self.max_tokens)

            # After refill
            print(
                f"After refill: tokens={state.tokens}, last_refill={state.last_refill}"
            )

            # Check if we have enough tokens
            if state.tokens >= tokens:
                state.tokens -= tokens
                print(f"Consumed {tokens} tokens, {state.tokens} remaining")
                return 0.0  # Consumed immediately, no wait needed

            # Not enough tokens, calculate wait time
            additional_tokens_needed = tokens - state.tokens
            wait_time = additional_tokens_needed / self.rate
            print(
                f"Not enough tokens: need {additional_tokens_needed} more, wait_time={wait_time}"
            )

            # If raise_on_limit is True, raise an exception instead of waiting
            if raise_on_limit:
                print(f"Raising TokenBucketError with wait_time={wait_time}")
                raise TokenBucketError(
                    message="Token bucket rate limit exceeded",
                    wait_time=wait_time,
                    bucket_name=self.get_name(scope),
                    rate=self.rate,
                    max_tokens=self.max_tokens,
                )

            # Consume remaining tokens (effectively setting to 0) before waiting
            state.tokens = 0.0
            print(f"Set tokens to 0.0 before waiting {wait_time} seconds")
            # The lock is released here

        # Wait outside the lock
        print(f"Sleeping for {wait_time} seconds")
        await asyncio.sleep(wait_time)
        print("Woke up after waiting")

        # After waiting, re-acquire lock and attempt to consume again
        # This ensures atomicity after the wait
        additional_wait = await self.consume(scope, tokens, raise_on_limit)
        return wait_time + additional_wait

    def get_name(self, scope: StateScope) -> str:
        return f"{scope}@{self.rate}rps(burst:{self.max_tokens})"

    async def reset(self, scope: StateScope) -> None:
        await self.state.reset(scope, self.state_factory)

    async def reset_full(self) -> None:
        await self.state.reset_full()
