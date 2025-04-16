"""
Callable cache middleware implementation.

This module provides a callable middleware implementation of the HTTP response caching
functionality, using the LifecycleMiddleware protocol instead of the class-based approach.
It supports pluggable caching strategies through a strategy pattern.
"""

import logging
from pickle import loads, dumps
from typing import Any, Awaitable, Callable, Dict

import rehttpx.middleware.logging
from ..middleware.context import RequestContext
from ..metrics import MetricKeys
from .config import CacheConfig

logger = logging.getLogger("rehttpx")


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
            backend: Backend for storing and retrieving cached responses
        """
        self.backend = config.backend
        self.key_builder = config.key_builder
        self.strategy = config.strategy
        self.compression = config.compression_strategy

    async def initialize(self, config: Dict[str, Any]) -> None:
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
        # Check if the request is cacheable using the strategy
        if not self.strategy.is_cacheable(context):
            return await call_next(context)

        # Generate cache key - with the simplified interface, just call the key builder
        cache_key = self.key_builder(context.request)

        # Try to get from cache
        cached_data = await self.backend.get(cache_key)
        if cached_data:
            # Handle compressed data
            if self.compression and isinstance(cached_data, bytes):
                cached_data = self.compression.decompress(cached_data)

            # Deserialize the response
            response = loads(cached_data)

            # Check if we need to revalidate the cached response
            if self.strategy.should_revalidate(context.request, response):
                logger.debug(
                    f"[{context.request_id}] Cache hit requires revalidation for {context.request.url}"
                )

                # Record cache miss in metrics (since we can't use the cached response)
                if context.metrics_collector:
                    await context.metrics_collector.record_middleware_metric(
                        MetricKeys.CACHE_MISSES
                    )

                # Continue with the request
                return await call_next(context)

            # Cache hit - use the cached response
            context.response = response
            context.metrics.was_cached = True

            # Log cache hit
            rehttpx.middleware.logging.log_middleware_event(
                context.request_id,
                "CacheMiddleware",
                "cache_hit",
                {
                    "url": context.request.url,
                    "key": cache_key,
                    "status_code": response.status_code,
                    "content_length": len(response.content) if response.content else 0,
                },
            )

            # Record cache hit in metrics
            if context.metrics_collector:
                await context.metrics_collector.record_middleware_metric(
                    MetricKeys.CACHE_HITS
                )

            # Return early with cached response
            return context

        else:
            # Log cache miss
            rehttpx.middleware.logging.log_middleware_event(
                context.request_id,
                "CacheMiddleware",
                "cache_miss",
                {"url": context.request.url, "key": cache_key},
            )

            # Record cache miss in metrics
            if context.metrics_collector:
                await context.metrics_collector.record_middleware_metric(
                    MetricKeys.CACHE_MISSES
                )

        # Call the next middleware
        try:
            context = await call_next(context)
        except Exception as e:
            context.error = e
            raise

        # Cache the response if appropriate
        if context.response:
            await self._cache_response(context, cache_key)

        return context

    async def _cache_response(self, context: RequestContext, cache_key: str) -> None:
        """Cache a response if it's eligible.

        Args:
            context: The request context containing the response
            cache_key: The cache key to use
        """
        # Skip if already from cache or not cacheable
        if context.metrics.was_cached or not self.strategy.is_cacheable(context):
            return

        # Determine TTL using the strategy
        ttl = self.strategy.get_cache_ttl(context.response)
        if ttl <= 0:
            return

        # Serialize and cache the response
        try:
            # Serialize the response
            serialized = dumps(context.response)

            # Apply compression if enabled
            if self.compression:
                original_size = len(serialized)
                compressed = self.compression.compress(serialized)

                # Log compression details if compression was actually applied
                if len(compressed) != original_size:
                    logger.debug(
                        f"[{context.request_id}] Compressed response from {original_size} "
                        f"to {len(compressed)} bytes "
                        f"(ratio: {len(compressed) / original_size:.2f}, "
                        f"saved: {original_size - len(compressed)} bytes)"
                    )

                serialized = compressed

            # Store in cache
            await self.backend.set(cache_key, serialized, ttl)

            # Log caching details
            content_length = (
                len(context.response.content)
                if context.response and context.response.content
                else 0
            )
            status_code = context.response.status_code if context.response else 0
            logger.debug(
                f"[{context.request_id}] Cached response for {context.request.url} "
                f"(TTL: {ttl}s, status: {status_code}, "
                f"size: {content_length} bytes, key: {cache_key})"
            )

            # Record cache storage in metrics
            if context.metrics_collector:
                await context.metrics_collector.record_middleware_metric(
                    MetricKeys.CACHE_STORES
                )

        except Exception as e:
            # Log error but don't fail the request
            logger.error(f"[{context.request_id}] Failed to cache response: {e}")

            # Record cache error in metrics
            if context.metrics_collector:
                await context.metrics_collector.record_middleware_metric(
                    MetricKeys.CACHE_ERRORS
                )

    async def shutdown(self) -> None:
        """Clean up resources used by the middleware.

        This method is called when the middleware is being removed or when the
        application is shutting down. It closes the cache backend connection
        and performs any other necessary cleanup operations.
        """
        await self.backend.close()
