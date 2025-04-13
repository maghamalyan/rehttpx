import asyncio
import time
from collections import defaultdict
from typing import ClassVar, Dict, Optional, Set

from .bucket import TokenBucket


class GlobalRateLimitManager:
    """Manages rate limit state across client instances.

    This singleton class maintains token buckets for different
    client instances and hosts, ensuring thread-safe concurrent access.

    The manager provides efficient token bucket allocation with automatic
    cleanup of unused buckets to prevent memory leaks from abandoned
    client sessions.
    """

    _instance: ClassVar[Optional["GlobalRateLimitManager"]] = None
    _lock: ClassVar[asyncio.Lock]

    # Token bucket state per client instance
    _client_buckets: Dict[str, TokenBucket]
    _client_last_accessed: Dict[str, float]

    # Token bucket state per host within a client context
    _host_buckets: Dict[str, Dict[str, TokenBucket]]
    _host_last_accessed: Dict[str, Dict[str, float]]

    # Default cleanup threshold (30 minutes of inactivity)
    _cleanup_threshold: float = 30 * 60

    def __new__(cls):
        if cls._instance is None:
            cls._instance = super(GlobalRateLimitManager, cls).__new__(cls)
            cls._instance._client_buckets = {}
            cls._instance._client_last_accessed = {}
            cls._instance._host_buckets = defaultdict(dict)
            cls._instance._host_last_accessed = defaultdict(dict)
            cls._instance._lock = asyncio.Lock()
        return cls._instance

    async def get_client_bucket(
        self, client_id: str, rate: float, max_tokens: int
    ) -> TokenBucket:
        """Get or create a token bucket for a client.

        Args:
            client_id: Unique identifier for the client
            rate: Rate of token replenishment (tokens per second)
            max_tokens: Maximum number of tokens in the bucket

        Returns:
            A token bucket instance for the specified client
        """
        async with self._lock:
            if client_id not in self._client_buckets:
                self._client_buckets[client_id] = TokenBucket(rate, max_tokens)

            # Update last accessed time
            self._client_last_accessed[client_id] = time.monotonic()
            return self._client_buckets[client_id]

    async def get_host_bucket(
        self, client_id: str, host: str, rate: float, max_tokens: int
    ) -> TokenBucket:
        """Get or create a token bucket for a host within a client context.

        Args:
            client_id: Unique identifier for the client
            host: The hostname to create a bucket for
            rate: Rate of token replenishment (tokens per second)
            max_tokens: Maximum number of tokens in the bucket

        Returns:
            A token bucket instance for the specified host
        """
        async with self._lock:
            if host not in self._host_buckets[client_id]:
                self._host_buckets[client_id][host] = TokenBucket(rate, max_tokens)

            # Update last accessed time
            self._host_last_accessed[client_id][host] = time.monotonic()
            return self._host_buckets[client_id][host]

    async def cleanup_unused_buckets(
        self, threshold_seconds: Optional[float] = None
    ) -> int:
        """Clean up unused buckets that haven't been accessed within the threshold.

        Args:
            threshold_seconds: Number of seconds after which a bucket is considered unused.
                              Defaults to the manager's cleanup threshold if not specified.

        Returns:
            Number of buckets that were removed
        """
        if threshold_seconds is None:
            threshold_seconds = self._cleanup_threshold

        now = time.monotonic()
        clients_to_remove: Set[str] = set()
        hosts_to_remove: Dict[str, Set[str]] = defaultdict(set)
        removed_count = 0

        async with self._lock:
            # Find unused client buckets
            for client_id, last_accessed in self._client_last_accessed.items():
                if now - last_accessed > threshold_seconds:
                    clients_to_remove.add(client_id)

            # Find unused host buckets
            for client_id, hosts in self._host_last_accessed.items():
                for host, last_accessed in hosts.items():
                    if now - last_accessed > threshold_seconds:
                        hosts_to_remove[client_id].add(host)

            # Remove unused client buckets
            for client_id in clients_to_remove:
                del self._client_buckets[client_id]
                del self._client_last_accessed[client_id]
                removed_count += 1

            # Remove unused host buckets
            for client_id, hostsr in hosts_to_remove.items():
                for host in hostsr:
                    del self._host_buckets[client_id][host]
                    del self._host_last_accessed[client_id][host]
                    removed_count += 1

                # If all hosts for a client are removed, clean up the empty dictionaries
                if not self._host_buckets[client_id]:
                    del self._host_buckets[client_id]
                if not self._host_last_accessed[client_id]:
                    del self._host_last_accessed[client_id]

        return removed_count

    def set_cleanup_threshold(self, seconds: float) -> None:
        """Set the default cleanup threshold for unused buckets.

        Args:
            seconds: Number of seconds after which a bucket is considered unused
        """
        if seconds <= 0:
            raise ValueError("Cleanup threshold must be positive")
        self._cleanup_threshold = seconds
