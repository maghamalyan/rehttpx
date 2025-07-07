import asyncio
import time

from .bucket_state import TokenBucketState
from ...errors.exceptions import TokenBucketError
from .interface import RateLimiter
from ...state.manager import StateScope, ScopedState
from .config import TokenBucketConfig
from rehttpx.logging import get_logger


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

    # module logger
    logger = get_logger(__name__)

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

        # Structured debug for attempt
        self.logger.debug(
            "Attempting token consumption",
            extra={
                "event": "token_consume_attempt",
                "tokens": tokens,
                "raise_on_limit": raise_on_limit,
                "scope": str(scope),
            },
        )

        await self.state.ensure_scope(scope, self.state_factory)
        # Attempt to consume tokens within the lock provided by state.get
        async with self.state.get(scope) as state:
            # Before refill
            state.refill(self.rate, self.max_tokens)

            # After refill
            self.logger.debug(
                "Bucket refilled",
                extra={
                    "event": "bucket_refill",
                    "tokens": state.tokens,
                    "last_refill": state.last_refill,
                },
            )

            # Check if we have enough tokens
            if state.tokens >= tokens:
                state.tokens -= tokens
                self.logger.debug(
                    "Tokens consumed",
                    extra={
                        "event": "tokens_consumed",
                        "consumed": tokens,
                        "remaining": state.tokens,
                        "scope": str(scope),
                    },
                )
                return 0.0  # Consumed immediately, no wait needed

            # Not enough tokens, calculate wait time
            additional_tokens_needed = tokens - state.tokens
            wait_time = additional_tokens_needed / self.rate
            self.logger.debug(
                "Insufficient tokens",
                extra={
                    "event": "insufficient_tokens",
                    "needed": additional_tokens_needed,
                    "wait_time": wait_time,
                    "scope": str(scope),
                },
            )

            # If raise_on_limit is True, raise an exception instead of waiting
            if raise_on_limit:
                self.logger.debug(
                    "Raising TokenBucketError",
                    extra={
                        "event": "token_bucket_error",
                        "wait_time": wait_time,
                        "scope": str(scope),
                    },
                )
                raise TokenBucketError(
                    message="Token bucket rate limit exceeded",
                    wait_time=wait_time,
                    bucket_name=self.get_name(scope),
                    rate=self.rate,
                    max_tokens=self.max_tokens,
                )

            # Consume remaining tokens (effectively setting to 0) before waiting
            state.tokens = 0.0
            self.logger.debug(
                "Tokens depleted, entering wait",
                extra={
                    "event": "tokens_depleted",
                    "wait_time": wait_time,
                    "scope": str(scope),
                },
            )
            # The lock is released here

        # Wait outside the lock
        self.logger.debug(
            "Sleeping to replenish tokens",
            extra={
                "event": "sleep",
                "wait_time": wait_time,
                "scope": str(scope),
            },
        )
        await asyncio.sleep(wait_time)
        self.logger.debug(
            "Woke up after waiting",
            extra={"event": "wake", "scope": str(scope)},
        )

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
