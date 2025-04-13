import asyncio
import time
from typing import Optional

from rehttpx.errors.exceptions import TokenBucketError


class TokenBucket:
    """Token bucket algorithm implementation for rate limiting.

    This implementation is asyncio-safe, using a lock to synchronize
    access to the bucket state during refills and token consumption.

    Features:
    - Precise token replenishment based on elapsed time
    - Non-blocking consumption with wait time calculation
    - Thread-safe and asyncio-safe with proper synchronization
    - Prevents resource contention by waiting outside critical sections
    """

    def __init__(self, rate: float, max_tokens: int):
        """Initialize the token bucket.

        Args:
            rate: Rate of token replenishment (tokens per second)
            max_tokens: Maximum number of tokens in the bucket

        Raises:
            ValueError: If rate or max_tokens are not positive
        """
        if rate <= 0:
            raise ValueError("Rate must be positive")
        if max_tokens <= 0:
            raise ValueError("Max tokens must be positive")

        self.rate = float(rate)
        self.max_tokens = int(max_tokens)
        self.tokens: float = float(max_tokens)
        self.last_refill = time.monotonic()
        self._lock = asyncio.Lock()

    def _refill(self) -> None:
        """Refill tokens based on elapsed time.

        This method must be called within a lock to be thread-safe.
        """
        now = time.monotonic()
        elapsed = now - self.last_refill

        # Calculate new tokens to add
        if elapsed > 0:
            new_tokens = elapsed * self.rate
            self.tokens = min(float(self.max_tokens), self.tokens + float(new_tokens))
            self.last_refill = now

    async def consume(
        self,
        tokens: int = 1,
        raise_on_limit: bool = False,
        bucket_name: Optional[str] = None,
    ) -> float:
        """Try to consume tokens from the bucket.

        This method is thread-safe and will properly synchronize access
        to the bucket across multiple coroutines. When there are insufficient
        tokens available, the method will wait the appropriate time outside
        the critical section to avoid blocking other consumers.

        Args:
            tokens: Number of tokens to consume (must be positive)
            raise_on_limit: If True, raises TokenBucketError instead of waiting
            bucket_name: Optional name for the bucket for better error reporting

        Returns:
            Wait time in seconds (0 if no wait needed)

        Raises:
            ValueError: If requested tokens exceed max_tokens or are not positive
            TokenBucketError: If raise_on_limit is True and not enough tokens are available
        """
        if tokens <= 0:
            raise ValueError("Token count must be positive")

        if tokens > self.max_tokens:
            raise ValueError(
                f"Requested tokens ({tokens}) exceed maximum ({self.max_tokens})"
            )

        wait_time = 0.0
        should_wait = False

        # First critical section: check and potentially consume tokens
        async with self._lock:
            self._refill()

            # If we have enough tokens, consume them immediately
            if self.tokens >= tokens:
                self.tokens -= tokens
                return 0.0

            # Calculate time to wait until we have enough tokens
            additional_tokens_needed = tokens - self.tokens
            wait_time = additional_tokens_needed / self.rate

            # If we're configured to raise instead of wait, do so
            if raise_on_limit:
                raise TokenBucketError(
                    message="Token bucket rate limit exceeded",
                    wait_time=wait_time,
                    bucket_name=bucket_name,
                    rate=self.rate,
                    max_tokens=self.max_tokens,
                )

            should_wait = True

            # We'll temporarily set tokens to zero, since we're "reserving" them
            # This prevents other consumers from calculating wait times based on
            # tokens that are already claimed
            self.tokens = 0.0

        # If we need to wait, do it outside the critical section
        if should_wait:
            # Wait outside the critical section to avoid blocking other consumers
            await asyncio.sleep(wait_time)

            # Re-acquire the lock to safely consume tokens
            async with self._lock:
                self._refill()  # Refill again after waiting
                # Since we already set tokens to 0 above, we don't need to
                # subtract again. However, we should ensure any new tokens
                # that accumulated during the wait are properly accounted for.
                # If there are new tokens beyond what we need, keep them.
                if self.tokens > tokens:
                    self.tokens -= tokens

        return wait_time

    async def try_consume(
        self,
        tokens: int = 1,
        raise_on_limit: bool = False,
        bucket_name: Optional[str] = None,
    ) -> bool:
        """Try to consume tokens from the bucket without waiting.

        This method is thread-safe and will immediately return if there
        are not enough tokens available.

        Args:
            tokens: Number of tokens to consume
            raise_on_limit: If True, raises TokenBucketError instead of returning False
            bucket_name: Optional name for the bucket for better error reporting

        Returns:
            True if tokens were consumed, False if insufficient tokens

        Raises:
            ValueError: If requested tokens exceed max_tokens or are not positive
            TokenBucketError: If raise_on_limit is True and not enough tokens are available
        """
        if tokens <= 0:
            raise ValueError("Token count must be positive")

        if tokens > self.max_tokens:
            raise ValueError(
                f"Requested tokens ({tokens}) exceed maximum ({self.max_tokens})"
            )

        async with self._lock:
            self._refill()

            if self.tokens >= tokens:
                self.tokens -= tokens
                return True

            # If raising is enabled, determine wait time and raise
            if raise_on_limit:
                additional_tokens_needed = tokens - self.tokens
                wait_time = additional_tokens_needed / self.rate

                raise TokenBucketError(
                    message="Token bucket rate limit exceeded",
                    wait_time=wait_time,
                    bucket_name=bucket_name,
                    rate=self.rate,
                    max_tokens=self.max_tokens,
                )

            return False
