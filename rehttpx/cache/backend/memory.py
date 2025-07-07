"""
In-memory cache backend implementation.

This module provides :class:`MemoryCacheBackend`, a lightweight cache store
that keeps responses in the current Python process memory with optional
**time-to-live (TTL)** eviction.  It is ideal for:

• Single-process applications
• Unit tests where deterministic, fast storage is required
• Scenarios where external services (e.g. Redis) are unavailable or
  overkill

Unlike distributed backends, the cache is **not** shared across multiple
processes or machines and is flushed when the application exits.

Quick start
-----------
Use through the backend factory::

    >>> from rehttpx.cache.backend import MemoryCacheBackendConfig
    >>> from rehttpx.cache.backend.factory import from_config
    >>> cache = from_config(MemoryCacheBackendConfig(max_size=1000))

Or wire it directly into :class:`rehttpx.ReClient`::

    >>> from rehttpx import ReClient
    >>> from rehttpx.cache import CacheMiddleware, CacheConfig
    >>> from rehttpx.cache.backend import MemoryCacheBackendConfig
    >>> backend = MemoryCacheBackendConfig()
    >>> client = ReClient(cache=CacheConfig())

Security considerations
~~~~~~~~~~~~~~~~~~~~~~~
Because cached data lives in RAM, ensure your host system is secured.  No
encryption at rest is provided.
"""

import asyncio
import time
from typing import Dict, Optional, Tuple

from .config import MemoryCacheBackendConfig
from .interface import CacheBackend
from rehttpx.logging import get_logger

logger = get_logger(__name__)


class MemoryCacheBackend(CacheBackend):
    """In-memory cache implementation with TTL support.

    The backend stores each entry as a tuple ``(value: bytes, expiry: float)``
    in an internal dict protected by an :class:`asyncio.Lock`.  When
    ``max_size`` is reached the *oldest* key (in insertion order) is evicted.

    Thread-safety / coroutine-safety
    --------------------------------
    Accesses are serialised with a single lock which is sufficient for the
    typical light workloads this backend targets.  If you expect a large
    number of concurrent requests consider using the Redis backend instead.
    """

    def __init__(self, config: MemoryCacheBackendConfig):
        """Initialize the in-memory cache with configuration.

        Args:
            config: Configuration options for the memory cache including:
                   - max_size: Maximum number of items to store
                   - default_ttl: Default time-to-live in seconds
        """
        self._config = config
        self._lock = asyncio.Lock()
        # Store items as (value, expiry) tuples
        self._cache: Dict[str, Tuple[bytes, float]] = {}

    async def initialize(self) -> None:
        """Initialize the cache backend (no-op for in-memory cache).

        This method is provided to satisfy the CacheBackend protocol but doesn't
        need to do anything for the in-memory implementation.
        """
        # Nothing to initialize for in-memory cache
        pass

    async def get(self, key: str) -> Optional[bytes]:
        """Retrieve an item from the cache if it exists and hasn't expired.

        This method checks if the key exists and if the associated item
        has not yet expired. Expired items are automatically removed when accessed.

        Args:
            key: The unique identifier for the cached item

        Returns:
            The cached value as bytes if found and not expired, None otherwise
        """
        async with self._lock:
            if key not in self._cache:
                logger.debug(
                    "Cache miss",
                    extra={"event": "cache_miss", "key": key},
                )
                return None

            value, expiry = self._cache[key]

            # Check if the item has expired
            if expiry < time.time():
                # Remove expired item
                del self._cache[key]
                logger.debug(
                    "Cache expired",
                    extra={"event": "cache_expired", "key": key},
                )
                return None

            logger.debug(
                "Cache hit",
                extra={"event": "cache_hit", "key": key},
            )
            return value

    async def set(self, key: str, value: bytes, ttl: Optional[int] = None) -> None:
        """Store an item in the cache with expiration time.

        This method stores the given value with an expiration time.
        If the cache is at maximum capacity and a new key is being added, the oldest item
        (by insertion order) will be evicted.

        Args:
            key: The unique identifier for the cached item
            value: The data to cache, as bytes
            ttl: Optional time-to-live in seconds. If None, the configured
                 default TTL will be used. If 0 or negative, the item will expire
                 immediately.
        """
        async with self._lock:
            # Use provided TTL or default
            ttl = ttl if ttl is not None else self._config.default_ttl

            # Handle zero or negative TTL - item should expire immediately
            if ttl <= 0:
                # If the key exists, just delete it
                if key in self._cache:
                    del self._cache[key]
                logger.debug(
                    "Cache set skipped due to non-positive TTL",
                    extra={"event": "cache_set_skip", "key": key, "ttl": ttl},
                )
                # Don't store the item at all
                return

            expiry = time.time() + ttl

            # Ensure we don't exceed max size by removing oldest items if needed
            # Check size *before* potentially adding a new key
            current_size = len(self._cache)
            is_new_key = key not in self._cache

            if is_new_key and 0 < self._config.max_size <= current_size:
                # Simple strategy: remove the first item found by iteration
                # (Dictionary order is insertion order in Python 3.7+)
                if self._cache:
                    oldest_key = next(iter(self._cache))
                    del self._cache[oldest_key]
                    logger.debug(
                        "Cache eviction (max size reached)",
                        extra={"event": "cache_evicted", "evicted_key": oldest_key},
                    )

            # Store the value directly (no weak reference)
            self._cache[key] = (value, expiry)
            logger.debug(
                "Cache set",
                extra={"event": "cache_set", "key": key, "ttl": ttl},
            )

    async def delete(self, key: str) -> None:
        """Delete an item from the cache by its key.

        This method removes an item from the cache if it exists.
        It's a no-op if the key doesn't exist.

        Args:
            key: The unique identifier for the cached item to delete
        """
        async with self._lock:
            if key in self._cache:
                del self._cache[key]
                logger.debug(
                    "Cache delete",
                    extra={"event": "cache_delete", "key": key},
                )

    async def clear(self) -> None:
        """Clear all items from the in-memory cache.

        This method removes all items from the cache, effectively
        resetting it to an empty state.
        """
        async with self._lock:
            self._cache.clear()
            logger.debug(
                "Cache cleared",
                extra={"event": "cache_cleared", "size": len(self._cache)},
            )

    async def close(self) -> None:
        """Close the cache resources (no-op for in-memory cache).

        Since the in-memory cache doesn't maintain external connections or
        resources, this method doesn't need to do anything. It's included
        to satisfy the CacheBackend interface.
        """
        # Nothing to close for in-memory cache
        pass
