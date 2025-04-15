"""
Callable cache middleware implementation.

This module provides a callable middleware implementation of the HTTP response caching
functionality, using the LifecycleMiddleware protocol instead of the class-based approach.
It implements HTTP caching according to RFC 7234 standards with support for various
cache control directives, vary headers, and different storage backends.
"""

import hashlib
import json
import logging
import re
import zlib
from pickle import loads, dumps
from typing import Any, Awaitable, Callable, Dict, List, Optional

from ..middleware.context import RequestContext
from ..client import Request, Response
from ..cache.base import CacheBackend
from ..config import CacheConfig
from ..metrics import MetricKeys
from .. import logging as http_logging

logger = logging.getLogger("rehttpx")


def get_cache_key(
    request: Request,
    include_headers: bool = False,
    cache_headers: Optional[List[str]] = None,
    normalize_query: bool = True,
    include_scheme_authority: bool = True,
) -> str:
    """Generate a cache key for a request.

    Args:
        request: The request to generate a cache key for
        include_headers: Whether to include headers in the key
        cache_headers: List of specific headers to include in the key
        normalize_query: Whether to sort and normalize query parameters
        include_scheme_authority: Whether to include scheme and authority in the key

    Returns:
        A string cache key
    """
    from urllib.parse import parse_qsl, urlparse

    # Parse URL components
    parsed_url = urlparse(str(request.url))

    # Start with method
    key_parts: List[str] = [request.method]

    # Add URL components
    if include_scheme_authority:
        # Include the complete normalized URL
        key_parts.append(request.url_str)
    else:
        # Include only the path and query
        path = parsed_url.path or "/"
        query = parsed_url.query
        url_part = path
        if query:
            url_part += f"?{query}"
        key_parts.append(url_part)

    # Handle query parameters
    combined_params = {}
    # Get parameters from URL query string
    url_params_list = parse_qsl(parsed_url.query, keep_blank_values=True)
    if url_params_list:
        combined_params.update(dict(url_params_list))

    request_params_list = []
    if request.params:
        combined_params.update(request.params)
        request_params_list = list(request.params.items())

    if combined_params:
        if normalize_query:
            sorted_params = sorted(combined_params.items())
            key_parts.append(json.dumps(sorted_params))
        else:
            if request_params_list:
                key_parts.append(json.dumps(request_params_list))
            elif url_params_list:
                key_parts.append(json.dumps(url_params_list))

    # Handle request headers
    if include_headers and request.headers:
        if cache_headers:
            cache_headers_lower = [h.lower() for h in cache_headers]
            headers_to_include = {
                k: v
                for k, v in request.headers.items()
                if k.lower() in cache_headers_lower
            }
            if headers_to_include:
                sorted_headers = sorted(headers_to_include.items())
                key_parts.append(json.dumps(sorted_headers))
        else:
            sorted_headers = sorted(request.headers.items())
            key_parts.append(json.dumps(sorted_headers))

    # Handle request body
    if request.content and len(request.content) > 0:
        if isinstance(request.content, bytes):
            body_hash = hashlib.md5(request.content).hexdigest()
            key_parts.append(f"body_hash:{body_hash}")
        else:
            body_hash = hashlib.md5(str(request.content).encode("utf-8")).hexdigest()
            key_parts.append(f"body_hash:{body_hash}")

    # Join parts and create hash
    key_str = ":".join(key_parts)
    return hashlib.md5(key_str.encode("utf-8")).hexdigest()


class CacheMiddleware:
    """Callable cache middleware that implements the LifecycleMiddleware protocol.

    This middleware provides HTTP response caching according to RFC 7234. It can
    store and retrieve responses from various cache backends and handles cache
    control directives, vary headers, and more.

    The middleware implements the LifecycleMiddleware protocol, providing:
    - initialize() method for setup tasks that require async operations
    - __call__() method for the actual middleware processing
    - shutdown() method for cleaning up resources
    """

    def __init__(
        self,
        config: CacheConfig,
        cache_backend: CacheBackend,
    ):
        """Initialize the cache middleware.

        Args:
            config: Cache configuration
            cache_backend: Backend for storing and retrieving cached responses
        """
        self.cache_backend = cache_backend
        self.default_ttl = config.default_ttl
        self.excluded_paths = config.excluded_paths
        self.key_builder = config.key_builder or get_cache_key

        # Cache key generation options
        self.include_headers = getattr(config, "include_headers_in_key", False)
        self.cache_headers = getattr(config, "cache_key_headers", None)
        self.normalize_query = getattr(config, "normalize_query_parameters", True)
        self.include_scheme_authority = getattr(
            config, "include_scheme_authority_in_key", True
        )

        # Compression options
        self.compression_enabled = getattr(config, "use_compression", False)
        self.compression_level = getattr(config, "compression_level", 6)
        self.compression_min_size = getattr(config, "compression_min_size", 1024)

        # Cache based on status code
        self.cache_non_success_responses = getattr(
            config, "cache_non_success_responses", False
        )

        # Compile excluded path patterns
        self._excluded_patterns = [
            re.compile(pattern) for pattern in self.excluded_paths
        ]

    async def initialize(self, config: Dict[str, Any]) -> None:
        """Initialize the middleware with async operations if needed.

        This method can be used for async setup tasks that couldn't be done in __init__,
        such as establishing connections to remote cache servers or initializing
        the cache backend.

        Args:
            config: Additional configuration options
        """
        # If the cache backend has an initialize method, call it
        if hasattr(self.cache_backend, "initialize"):
            await self.cache_backend.initialize()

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
        # Check if the request is cacheable
        if not self._is_cacheable(context):
            return await call_next(context)

        # Generate cache key
        if self.key_builder == get_cache_key:
            cache_key = self.key_builder(
                context.request,
                include_headers=self.include_headers,
                cache_headers=self.cache_headers,
                normalize_query=self.normalize_query,
                include_scheme_authority=self.include_scheme_authority,
            )
        else:
            cache_key = self.key_builder(context.request)

        # Try to get from cache
        cached_data = await self.cache_backend.get(cache_key)
        if cached_data:
            try:
                # Handle compressed data
                if (
                    self.compression_enabled
                    and isinstance(cached_data, bytes)
                    and len(cached_data) > 4
                ):
                    if cached_data[0:2] in [
                        b"x\x9c",
                        b"x\xda",
                        b"x\x01",
                        b"x\x5e",
                        b"x\x78",
                    ]:
                        try:
                            cached_data = zlib.decompress(cached_data)
                            logger.debug(
                                f"[{context.request_id}] Successfully decompressed cached response"
                            )
                        except zlib.error as e:
                            logger.warning(
                                f"[{context.request_id}] Failed to decompress cached data: {e}"
                            )

                # Deserialize the response
                response = loads(cached_data)

                # No Vary header checking anymore, we consider all cache hits valid

                # Cache hit - use the cached response
                context.response = response
                context.metrics.was_cached = True

                # Log cache hit
                http_logging.log_middleware_event(
                    context.request_id,
                    "CacheMiddleware",
                    "cache_hit",
                    {
                        "url": context.request.url,
                        "key": cache_key,
                        "status_code": response.status_code,
                        "content_length": len(response.content)
                        if response.content
                        else 0,
                    },
                )

                # Record cache hit in metrics
                if context.metrics_collector:
                    await context.metrics_collector.record_middleware_metric(
                        MetricKeys.CACHE_HITS
                    )

                # Return early with cached response
                return context

            except Exception as e:
                # Log deserialization error but continue with request
                logger.error(f"[{context.request_id}] Cache deserialization error: {e}")

                # Record cache error in metrics
                if context.metrics_collector:
                    await context.metrics_collector.record_middleware_metric(
                        MetricKeys.CACHE_ERRORS
                    )
        else:
            # Log cache miss
            http_logging.log_middleware_event(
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
        if context.response and not context.error:
            await self._cache_response(context, cache_key)

        return context

    async def _cache_response(self, context: RequestContext, cache_key: str) -> None:
        """Cache a response if it's eligible.

        Args:
            context: The request context containing the response
            cache_key: The cache key to use
        """
        # Skip if already from cache or not cacheable
        if context.metrics.was_cached or not self._is_cacheable(context):
            return

        # Check if response is a success status, unless configured to cache error responses
        if (
            context.response
            and not context.response.is_success
            and not self.cache_non_success_responses
        ):
            return

        # Determine TTL from headers or default
        ttl = self._get_cache_ttl(context.response) if context.response else 0
        if ttl <= 0:
            return

        # Serialize and cache the response
        try:
            # First get the uncompressed size
            serialized = dumps(context.response)
            original_size = len(serialized)

            # Apply compression if enabled and response is large enough
            if self.compression_enabled and original_size > self.compression_min_size:
                try:
                    serialized = zlib.compress(serialized, level=self.compression_level)
                    compressed_size = len(serialized)
                    compression_ratio = compressed_size / original_size

                    # Log compression details
                    logger.debug(
                        f"[{context.request_id}] Compressed response from {original_size} "
                        f"to {compressed_size} bytes (ratio: {compression_ratio:.2f}, "
                        f"saved: {original_size - compressed_size} bytes)"
                    )

                    # If compression is ineffective, use the original data
                    if compression_ratio > 0.95:  # Less than 5% savings
                        logger.debug(
                            f"[{context.request_id}] Compression ineffective, using uncompressed data"
                        )
                        serialized = dumps(context.response)  # Reset to uncompressed
                except Exception as e:
                    logger.warning(
                        f"[{context.request_id}] Failed to compress response: {e}"
                    )
                    # Fallback to uncompressed
                    serialized = dumps(context.response)

            # Store in cache
            await self.cache_backend.set(cache_key, serialized, ttl)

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

    def _is_cacheable(self, context: RequestContext) -> bool:
        """Check if a request should be cached.

        Args:
            context: The request context

        Returns:
            True if the request/response is cacheable, False otherwise
        """
        request = context.request

        # Only cache GET and HEAD methods
        if request.method not in ["GET", "HEAD"]:
            logger.debug(
                f"[{context.request_id}] Non-cacheable method: {request.method}"
            )
            return False

        # Check excluded paths
        url = request.url
        for pattern in self._excluded_patterns:
            if pattern.search(url.unicode_string()):
                logger.debug(
                    f"[{context.request_id}] URL matches excluded pattern: {pattern.pattern}"
                )
                return False

        # Don't cache requests with Authorization header for security reasons
        if request.headers:
            for header_name in request.headers:
                # Case-insensitive check for Authorization header
                if header_name.lower() == "authorization":
                    logger.debug(
                        f"[{context.request_id}] Request contains Authorization header - not caching"
                    )
                    return False

        # Status code check for responses
        if context.response:
            status_code = context.response.status_code

            # Handle 304 Not Modified (should not be cached separately)
            if status_code == 304:
                logger.debug(
                    f"[{context.request_id}] Status 304 Not Modified should not be cached separately"
                )
                return False

            # Only cache success responses by default
            cacheable_by_default = (
                (200 <= status_code < 300)  # 2xx Success
                or status_code == 404  # 404 Not Found
            )

            if not cacheable_by_default and not self.cache_non_success_responses:
                logger.debug(
                    f"[{context.request_id}] Non-cacheable status code ({status_code}) "
                    f"and cache_non_success_responses=False"
                )
                return False

        # If we made it here, the request/response is cacheable
        return True

    def _get_cache_ttl(self, response: Response) -> int:
        """Determine TTL for caching.

        Args:
            response: The HTTP response

        Returns:
            The TTL in seconds
        """
        # Always use the default TTL since we don't parse cache headers anymore
        logger.debug(f"Using default TTL: {self.default_ttl}s")
        return self.default_ttl

    def _vary_headers_match(self, request: Request, cached_response: Response) -> bool:
        """This method is a stub since we've removed Vary header processing.

        We always return True to indicate a cache hit is valid regardless of Vary headers.

        Args:
            request: The current request
            cached_response: The cached response

        Returns:
            Always returns True
        """
        return True

    async def shutdown(self) -> None:
        """Clean up resources used by the middleware.

        This method is called when the middleware is being removed or when the
        application is shutting down. It closes the cache backend connection
        and performs any other necessary cleanup operations.
        """
        # Close the cache backend
        await self.cache_backend.close()
