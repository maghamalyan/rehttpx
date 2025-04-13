"""
Abstract base class for cache backend implementations.

This module defines the interface that all cache backends must implement.
It provides the contract for basic cache operations including get, set,
delete, clear, and close methods. The interface is designed to be minimal
yet complete for HTTP response caching needs.

Cache backends are used by the CacheMiddleware component to store and retrieve
HTTP responses. All operations are async to support asynchronous IO.
"""

from abc import ABC, abstractmethod
from typing import Optional


class CacheBackend(ABC):
    """
    Abstract base class defining the interface for cache storage implementations.

    This interface provides the fundamental operations needed for any cache
    backend implementation, including storing, retrieving, and managing cached
    data. All cache implementations in the library (such as memory and Redis)
    implement this interface.

    Concrete implementations must handle:
    - Serialization/deserialization of values if needed
    - Time-to-live (TTL) expiration management
    - Thread/async safety
    - Resource management (connections, memory)

    Custom cache backends should inherit from this class and implement all
    abstract methods.
    """

    @abstractmethod
    async def get(self: "CacheBackend", key: str) -> Optional[bytes]:
        """
        Retrieve an item from the cache by its key.

        Args:
            key: The unique identifier for the cached item.

        Returns:
            The cached value as bytes if found and not expired, None otherwise.
        """
        pass

    @abstractmethod
    async def set(
        self: "CacheBackend", key: str, value: bytes, ttl: Optional[int] = None
    ) -> None:
        """
        Store an item in the cache with an optional time-to-live.

        Args:
            key: The unique identifier for the cached item.
            value: The data to cache, as bytes.
            ttl: Optional time-to-live in seconds. If None, the backend's
                 default TTL should be used.
        """
        pass

    @abstractmethod
    async def delete(self: "CacheBackend", key: str) -> None:
        """
        Delete an item from the cache by its key.

        Args:
            key: The unique identifier for the cached item to delete.
        """
        pass

    @abstractmethod
    async def clear(self: "CacheBackend") -> None:
        """
        Clear all items from the cache.

        This is a potentially destructive operation and should be used with caution,
        especially in shared cache environments.
        """
        pass

    @abstractmethod
    async def close(self: "CacheBackend") -> None:
        """
        Close connections and release resources.

        This method should be called when the cache is no longer needed to ensure
        proper cleanup of resources. Implementations should make this method safe
        to call multiple times (idempotent).
        """
        pass
