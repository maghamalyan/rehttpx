"""
In-memory cache backend implementation.

This module provides a simple in-memory cache implementation that stores
data in local memory with TTL-based expiration. It's suitable
for single-process applications or when simplicity is preferred over distributed capabilities.

"""

import asyncio
import time
import logging
from typing import Dict, Optional, Tuple

from .config import MemoryCacheBackendConfig

logger = logging.getLogger("rehttpx.cache")


class MemoryCacheBackend:
    """In-memory cache implementation with TTL support.

    This cache implementation stores data in memory with expiration time
    support. It allows for fast read/write operations and automatic expiration
    of cached items based on TTL.

    Features:
    - Fast read/write operations (no network/disk latency)
    - Automatic expiration of cached items based on TTL
    - Maximum cache size limitation with LRU-like eviction
    - Thread-safe operations through asyncio locks

    Limitations:
    - Not shared across processes or servers
    - Limited by available memory
    - Cache is lost when process restarts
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
        logger.debug("Initialized memory cache backend without weak references")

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
                return None

            value, expiry = self._cache[key]

            # Check if the item has expired
            if expiry < time.time():
                # Remove expired item
                del self._cache[key]
                logger.debug(f"Expired key '{key}' removed from cache")
                return None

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
                # Don't store the item at all
                return

            expiry = time.time() + ttl

            # Ensure we don't exceed max size by removing oldest items if needed
            # Check size *before* potentially adding a new key
            current_size = len(self._cache)
            is_new_key = key not in self._cache

            if (
                is_new_key
                and self._config.max_size > 0
                and current_size >= self._config.max_size
            ):
                # Simple strategy: remove the first item found by iteration
                # (Dictionary order is insertion order in Python 3.7+)
                if self._cache:
                    oldest_key = next(iter(self._cache))
                    del self._cache[oldest_key]
                    logger.debug(
                        f"Evicted oldest item with key '{oldest_key}' from cache"
                    )

            # Store the value directly (no weak reference)
            self._cache[key] = (value, expiry)
            logger.debug(f"Stored key '{key}' with TTL {ttl}s")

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
                logger.debug(f"Deleted key '{key}' from cache")

    async def clear(self) -> None:
        """Clear all items from the in-memory cache.

        This method removes all items from the cache, effectively
        resetting it to an empty state.
        """
        async with self._lock:
            item_count = len(self._cache)
            self._cache.clear()
            logger.debug(f"Cleared in-memory cache ({item_count} items)")

    async def close(self) -> None:
        """Close the cache resources (no-op for in-memory cache).

        Since the in-memory cache doesn't maintain external connections or
        resources, this method doesn't need to do anything. It's included
        to satisfy the CacheBackend interface.
        """
        # Nothing to close for in-memory cache
        pass
