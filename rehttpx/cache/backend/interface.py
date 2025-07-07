"""
Cache backend protocol definition.

This module defines :class:`CacheBackend`, a **runtime-checkable**
:class:`typing.Protocol` that every cache backend in *rehttpx* must
implement.  The protocol purposefully remains small—only the operations
required by :pyclass:`rehttpx.middleware.CacheMiddleware`—so that custom
backends can be written with minimal boilerplate.

Key design considerations
------------------------
• *Async-only API* – all operations are declared ``async`` to avoid blocking
  the event loop during I/O (e.g. network, disk).
• *Serializer-agnostic* – values are exchanged as ``bytes``.  Middleware is
  responsible for serialising/deserialising :pyclass:`httpx.Response`.
• *TTL support* – :pymeth:`set` accepts an optional ``ttl`` so each backend
  can apply per-item expiry.

Example
~~~~~~~
Here is a *no-op* backend useful for testing::

    from typing import Optional
    from rehttpx.cache.backend.interface import CacheBackend

    class NoopCache(CacheBackend):
        async def initialize(self) -> None: ...
        async def get(self, key: str) -> Optional[bytes]: return None
        async def set(self, key: str, value: bytes, ttl: Optional[int] = None) -> None: ...
        async def delete(self, key: str) -> None: ...
        async def clear(self) -> None: ...
        async def close(self) -> None: ...

Such implementation can then be injected via :func:`rehttpx.cache.backend.factory.from_config`
or wired manually into the middleware chain.
"""

from typing import Optional, Protocol, runtime_checkable


@runtime_checkable
class CacheBackend(Protocol):
    """Minimal async interface that all cache storage backends must expose.

    Implementations **must** be safe for concurrent use across multiple
    asyncio tasks and should strive to be idempotent where noted.  Unless
    otherwise documented, methods are expected to raise only subclasses of
    :class:`Exception` specific to the backend technology (e.g.
    ``aioredis.RedisError``).  The middleware will treat any raised
    exception as a cache *miss* and continue without failing the request.

    Developers are free to extend the API beyond this protocol but should
    remain backward-compatible with these core operations to keep plug-and-
    play capability.
    """

    async def initialize(self) -> None:
        """Initialize the cache backend, if needed.

        This method is called by the middleware to perform any necessary setup.
        """
        ...

    async def get(self, key: str) -> Optional[bytes]:
        """Retrieve an item from the cache by its key.

        Args:
            key: The unique identifier for the cached item.

        Returns:
            The cached value as bytes if found and not expired, None otherwise.
        """
        ...

    async def set(self, key: str, value: bytes, ttl: Optional[int] = None) -> None:
        """Store an item in the cache with an optional time-to-live.

        Args:
            key: The unique identifier for the cached item.
            value: The data to cache, as bytes.
            ttl: Optional time-to-live in seconds. If None, the backend's
                 default TTL should be used.
        """
        ...

    async def delete(self, key: str) -> None:
        """Delete an item from the cache by its key.

        Args:
            key: The unique identifier for the cached item to delete.
        """
        ...

    async def clear(self) -> None:
        """Clear all items from the cache.

        This is a potentially destructive operation and should be used with caution,
        especially in shared cache environments.
        """
        ...

    async def close(self) -> None:
        """Close connections and release resources.

        This method should be called when the cache is no longer needed to ensure
        proper cleanup of resources. Implementations should make this method safe
        to call multiple times (idempotent).
        """
        ...
