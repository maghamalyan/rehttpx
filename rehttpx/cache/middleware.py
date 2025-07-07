"""
Callable cache middleware implementation.

This module provides a callable middleware implementation of the HTTP response caching
functionality, using the LifecycleMiddleware protocol instead of the class-based approach.
It supports pluggable caching strategies through a strategy pattern.
"""

from pickle import loads, dumps
from typing import Awaitable, Callable

from ..middleware.context import RequestContext
from .config import CacheConfig
from rehttpx.telemetry import (
    cache_hit_counter,
    cache_miss_counter,
    cache_store_counter,
    cache_error_counter,
    cache_bypass_counter,
    cache_revalidation_counter,
    cache_response_size_gauge,
    cache_ttl_gauge,
    cache_compression_ratio_gauge,
    cache_compression_bytes_saved_gauge,
    record_latency,
)
from rehttpx.logging import get_logger

logger = get_logger(__name__)


class CacheMiddleware:
    """Callable cache middleware that implements the LifecycleMiddleware protocol.

    This middleware provides HTTP response caching using a strategy pattern for
    caching decisions. It can store and retrieve responses from various cache backends
    with configurable caching policies.

    The middleware implements the LifecycleMiddleware protocol, providing:
    - initialize() method for setup tasks that require async operations
    - __call__() method for the actual middleware processing
    - shutdown() method for cleaning up resources
    """

    def __init__(self, config: CacheConfig):
        """Initialize the cache middleware.

        Args:
            config: Cache configuration
        """
        self.backend = config.get_backend()
        self.key_builder = config.get_key_builder()
        self.strategy = config.get_strategy()
        self.compression = config.get_compression_strategy()

    async def initialize(self) -> None:
        """Initialize the middleware with async operations if needed.

        This method can be used for async setup tasks that couldn't be done in __init__,
        such as establishing connections to remote cache servers or initializing
        the cache backend.

        Args:
            config: Additional configuration options
        """
        await self.backend.initialize()

    async def __call__(
        self,
        context: RequestContext,
        call_next: Callable[[RequestContext], Awaitable[RequestContext]],
    ) -> RequestContext:
        """Process the request through this middleware.

        Args:
            context: The current request context
            call_next: Function to call the next middleware in the chain

        Returns:
            The processed request context
        """
        if not self.strategy.is_cacheable(context):
            return await call_next(context)

        cache_key = self.key_builder(context.request)
        async with record_latency({"op": "cache_load"}):
            cached_data = await self.backend.get(cache_key)

        if cached_data:
            if self.compression and isinstance(cached_data, bytes):
                try:
                    cached_data = self.compression.decompress(cached_data)
                except Exception:
                    cache_error_counter.add(1, {"reason": "decompression_error"})
                    raise
            try:
                response = loads(cached_data)
            except Exception:
                cache_error_counter.add(1, {"reason": "deserialization_error"})
                raise

            if hasattr(response, "content") and response.content is not None:
                cache_response_size_gauge.set(len(response.content))

            # Check if we need to revalidate the cached response
            if self.strategy.should_revalidate(context.request, response):
                logger.debug(
                    "Cache hit requires revalidation",
                    extra={
                        "event": "cache_revalidate",
                        "request_id": str(context.request.id),
                        "url": str(context.request.url),
                    },
                )
                cache_miss_counter.add(1, {"reason": "revalidation"})
                cache_revalidation_counter.add(1)
                return await call_next(context)

            context.response = response

            # Structured cache hit log
            logger.debug(
                "Cache hit",
                extra={
                    "event": "cache_hit",
                    "request_id": str(context.request.id),
                    "url": str(context.request.url),
                    "key": cache_key,
                    "status_code": response.status_code,
                    "content_length": len(response.content)
                    if hasattr(response, "content") and response.content
                    else 0,
                },
            )

            cache_hit_counter.add(1)
            return context
        else:
            cache_miss_counter.add(1, {"reason": "miss"})
            # If cache bypassed (not a miss, but purposely not cached)
            if hasattr(context, "cache_bypassed") and context.cache_bypassed:
                cache_bypass_counter.add(1)

        context = await call_next(context)

        if context.response:
            await self._cache_response(context, cache_key)

        return context

    async def _cache_response(self, context: RequestContext, cache_key: str) -> None:
        """Cache a response if it's eligible.

        Args:
            context: The request context containing the response
            cache_key: The cache key to use
        """
        if not self.strategy.is_cacheable(context):
            return

        ttl = self.strategy.get_cache_ttl(context.response)
        if ttl <= 0:
            return

        try:
            serialized = dumps(context.response)
            if context.response and context.response.content is not None:
                cache_response_size_gauge.set(len(context.response.content))
            cache_ttl_gauge.set(ttl)

            if self.compression:
                original_size = len(serialized)
                try:
                    compressed = self.compression.compress(serialized)
                    # Record compression ratio and bytes saved
                    ratio = len(compressed) / original_size if original_size else 1.0
                    bytes_saved = original_size - len(compressed)
                    cache_compression_ratio_gauge.set(ratio)
                    cache_compression_bytes_saved_gauge.set(bytes_saved)
                except Exception:
                    cache_error_counter.add(1, {"reason": "compression_error"})
                    raise

                # Log compression details if compression was actually applied
                if len(compressed) != original_size:
                    logger.debug(
                        "Response compressed",
                        extra={
                            "event": "response_compressed",
                            "request_id": str(context.request.id),
                            "original_size": original_size,
                            "compressed_size": len(compressed),
                            "ratio": round(len(compressed) / original_size, 2)
                            if original_size
                            else 1.0,
                            "bytes_saved": original_size - len(compressed),
                        },
                    )
                serialized = compressed

            # Store in cache
            async with record_latency({"op": "cache_store"}):
                await self.backend.set(cache_key, serialized, ttl)

            # Log caching details
            content_length = (
                len(context.response.content)
                if context.response and context.response.content
                else 0
            )
            status_code = context.response.status_code if context.response else 0
            logger.debug(
                "Response cached",
                extra={
                    "event": "cache_store",
                    "request_id": str(context.request.id),
                    "url": str(context.request.url),
                    "ttl": ttl,
                    "status_code": status_code,
                    "size": content_length,
                    "key": cache_key,
                },
            )

            cache_store_counter.add(1)
        except Exception as e:
            logger.error(
                "Failed to cache response",
                extra={
                    "event": "cache_store_error",
                    "request_id": str(context.request.id),
                    "error": str(e),
                },
            )
            cache_error_counter.add(1, {"reason": type(e).__name__})

    async def shutdown(self) -> None:
        """Clean up resources used by the middleware.

        This method is called when the middleware is being removed or when the
        application is shutting down. It closes the cache backend connection
        and performs any other necessary cleanup operations.
        """
        await self.backend.close()
