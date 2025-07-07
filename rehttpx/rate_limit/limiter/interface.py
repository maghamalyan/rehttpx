"""Rate limiter protocol definition.

This module defines the :class:`RateLimiter` protocol that all rate limiting
implementations must follow. The protocol provides a consistent interface
for token consumption, state management, and scope-based rate limiting.
"""

from typing import Protocol, runtime_checkable

from ...state.manager import StateScope


@runtime_checkable
class RateLimiter(Protocol):
    """Protocol for rate limiting implementations.

    This protocol defines the interface that all rate limiters must implement
    to integrate with the Rehttpx rate limiting system. Implementations should
    provide token-based rate limiting with support for different scopes.

    The protocol supports:
    * Token consumption with configurable behavior on limits
    * Scope-based rate limiting (client-wide or per-host)
    * State management and reset capabilities
    * Async-safe operations for concurrent usage
    """

    async def consume(
        self, scope: StateScope, tokens: int = 1, raise_on_limit: bool = False
    ) -> float:
        """Consume tokens from the rate limiter.

        Args:
            scope: The scope for rate limiting (client or host-based)
            tokens: Number of tokens to consume (default: 1)
            raise_on_limit: If True, raise exception when limit exceeded
                           If False, return wait time needed

        Returns:
            Wait time in seconds (0.0 if consumed immediately)

        Raises:
            TokenBucketError: When raise_on_limit=True and limit exceeded
        """
        ...

    def get_name(self, scope: StateScope) -> str:
        """Get a unique name for the given scope.

        Args:
            scope: The scope to get a name for

        Returns:
            Unique string identifier for the scope
        """
        ...

    async def reset(self, scope: StateScope) -> None:
        """Reset rate limiting state for a specific scope.

        Args:
            scope: The scope to reset
        """
        ...

    async def reset_full(self) -> None:
        """Reset all rate limiting state across all scopes."""
        ...
