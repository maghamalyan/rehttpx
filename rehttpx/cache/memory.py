"""
In-memory cache backend implementation.

This module provides a simple in-memory cache implementation that stores
data in local memory with TTL-based expiration. It's suitable for single-process
applications or when simplicity is preferred over distributed capabilities.

The implementation uses asyncio locks for thread safety and handles automatic
expiration of cached items. It also implements a basic eviction policy when
the cache reaches its configured maximum size. Optionally, it can use weak
references to allow cached objects to be garbage collected when they are no
longer referenced elsewhere in the program.
"""

import asyncio
import time
import weakref
import logging
from typing import Dict, Optional, Tuple, Union, cast

from .base import CacheBackend
from ..config import MemoryCacheOptions

logger = logging.getLogger("rehttpx.cache")


class MemoryCacheBackend(CacheBackend):
    """
    Simple in-memory cache implementation with TTL support.

    This cache implementation stores data in memory (RAM) with expiration time
    support. It is suitable for local caching within a single process and when
    simplicity is preferred over distributed capabilities.

    Features:
    - Fast read/write operations (no network/disk latency)
    - Automatic expiration of cached items based on TTL
    - Maximum cache size limitation with LRU-like eviction
    - Thread-safe operations through asyncio locks
    - Optional weak reference support for memory management

    Limitations:
    - Not shared across processes or servers
    - Limited by available memory
    - Cache is lost when process restarts

    Example:
        >>> from rehttpx import MemoryCacheBackend, MemoryCacheOptions
        >>> cache = MemoryCacheBackend(
        ...     MemoryCacheOptions(max_size=1000, default_ttl=60)
        ... )
        >>> await cache.set("key", b"value", ttl=30)
        >>> value = await cache.get("key")

        # With weak references enabled
        >>> cache = MemoryCacheBackend(
        ...     MemoryCacheOptions(max_size=1000, default_ttl=60, use_weak_references=True)
        ... )
    """

    def __init__(self, config: MemoryCacheOptions):
        """
        Initialize the in-memory cache with configuration.

        Args:
            config: Configuration options for the memory cache including:
                   - max_size: Maximum number of items to store
                   - default_ttl: Default time-to-live in seconds
                   - use_weak_references: Whether to use weak references for cached values
        """
        self._config = config
        self._lock = asyncio.Lock()

        # Use different storage depending on weak reference setting
        if config.use_weak_references:
            logger.debug("Initializing memory cache with weak references")
            # Using WeakValueDictionary would only work for the values, not the expiry times
            # So we use a regular dict with weakref values
            self._cache: Dict[
                str, Tuple[Union[bytes, weakref.ReferenceType], float]
            ] = {}
        else:
            logger.debug("Initializing memory cache with strong references")
            self._cache: Dict[str, Tuple[bytes, float]] = {}  # type: ignore[no-redef]

    async def get(self, key: str) -> Optional[bytes]:
        """
        Retrieve an item from the cache if it exists and hasn't expired.

        This method checks if the key exists and if the associated item
        has not yet expired. Expired items are automatically removed when accessed.
        If weak references are enabled, it also checks if the referenced object
        still exists or has been garbage collected.

        Args:
            key: The unique identifier for the cached item

        Returns:
            The cached value as bytes if found and not expired, None otherwise
        """
        async with self._lock:
            if key not in self._cache:
                return None

            value_ref, expiry = self._cache[key]

            # Check if the item has expired
            if expiry < time.time():
                # Remove expired item
                del self._cache[key]
                return None

            # Handle weak references if enabled
            if self._config.use_weak_references:
                # If it's a weak reference, try to get the actual value
                if isinstance(value_ref, weakref.ReferenceType):
                    value = value_ref()
                    if value is None:
                        # Reference has been garbage collected
                        logger.debug(
                            f"Weak reference for key '{key}' was garbage collected"
                        )
                        del self._cache[key]
                        return None
                    return cast(bytes, value)

            # For regular strong references, just return the value
            return cast(bytes, value_ref)

    async def set(self, key: str, value: bytes, ttl: Optional[int] = None) -> None:
        """
        Store an item in the cache with expiration time.

        This method stores the given value with an expiration time. If the cache
        is at maximum capacity and a new key is being added, the oldest item
        (by insertion order) will be evicted.

        If weak references are enabled, the value will be stored as a weak reference,
        allowing it to be garbage collected if there are no other references to it.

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

            if is_new_key and current_size >= self._config.max_size:
                # Simple strategy: remove the first item found by iteration
                # (Dictionary order is insertion order in Python 3.7+)
                if self._cache:
                    oldest_key = next(iter(self._cache))
                    del self._cache[oldest_key]

            # Store as a weak reference if configured to do so
            if self._config.use_weak_references:
                # Create a weak reference to the value
                value_ref = weakref.ref(value)
                self._cache[key] = (value_ref, expiry)
                logger.debug(f"Stored key '{key}' as weak reference with TTL {ttl}s")
            else:
                # Store directly with strong reference (normal behavior)
                self._cache[key] = (value, expiry)

    async def delete(self, key: str) -> None:
        """
        Delete an item from the cache by its key.

        This method removes an item from the cache if it exists.
        It's a no-op if the key doesn't exist.

        Args:
            key: The unique identifier for the cached item to delete
        """
        async with self._lock:
            if key in self._cache:
                del self._cache[key]

    async def clear(self) -> None:
        """
        Clear all items from the in-memory cache.

        This method removes all items from the cache, effectively
        resetting it to an empty state.
        """
        async with self._lock:
            self._cache.clear()

    async def close(self) -> None:
        """
        Close the cache resources (no-op for in-memory cache).

        Since the in-memory cache doesn't maintain external connections or
        resources, this method doesn't need to do anything. It's included
        to satisfy the CacheBackend interface.
        """
        # Nothing to close for in-memory cache
        pass
