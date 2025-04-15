"""
Callable cache middleware implementation.

This module provides a callable middleware implementation of the HTTP response caching
functionality, using the LifecycleMiddleware protocol instead of the class-based approach.
It implements HTTP caching according to RFC 7234 standards with support for various
cache control directives, vary headers, and different storage backends.
"""

import email.utils
import hashlib
import json
import logging
import re
import time
import zlib
from pickle import loads, dumps
from typing import Any, Awaitable, Callable, Dict, List, Optional

from ..middleware.interface import LifecycleMiddleware, Middleware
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
        self.respect_cache_control = config.respect_cache_control_headers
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
        
        # RFC compliance options
        self.cache_vary_headers = getattr(config, "cache_vary_headers", True)
        self.respect_expires_header = getattr(config, "respect_expires_header", True)
        self.cache_non_success_responses = getattr(
            config, "cache_non_success_responses", False
        )
        
        # Compile excluded path patterns
        self._excluded_patterns = [
            re.compile(pattern) for pattern in self.excluded_paths
        ]
        
        # Standard headers that affect caching
        self.standard_vary_headers = {
            "accept",
            "accept-language",
            "accept-encoding",
            "accept-charset",
            "user-agent",
            "origin",
        }
        
        # Standard headers that shouldn't vary caching
        self.non_varying_headers = {
            "connection",
            "keep-alive",
            "proxy-connection",
            "transfer-encoding",
            "te",
            "trailer",
            "proxy-authorization",
            "proxy-authenticate",
            "upgrade",
            "content-length",
            "content-range",
        }
    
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
        call_next: Callable[[RequestContext], Awaitable[RequestContext]]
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
                
                # Check for Vary header conditions
                if self.cache_vary_headers and not self._vary_headers_match(
                    context.request, response
                ):
                    logger.debug(
                        f"[{context.request_id}] Cache miss due to Vary header mismatch for {context.request.url}"
                    )
                    
                    # Record cache miss in metrics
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
                http_logging.log_middleware_event(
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
        if not context.response.is_success and not self.cache_non_success_responses:
            return
        
        # Determine TTL from headers or default
        ttl = self._get_cache_ttl(context.response)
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
            content_length = len(context.response.content) if context.response.content else 0
            logger.debug(
                f"[{context.request_id}] Cached response for {context.request.url} "
                f"(TTL: {ttl}s, status: {context.response.status_code}, "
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
        """Check if a request is cacheable according to RFC 7234.
        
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
        
        # Check request cache control headers
        if request.headers:
            cache_control = request.headers.get("Cache-Control", "")
            pragma = request.headers.get("Pragma", "")
            
            # Parse Cache-Control directives
            directives: Dict[str, Any] = {}
            for part in cache_control.split(","):
                part = part.strip().lower()
                if not part:
                    continue
                
                if "=" in part:
                    key, value = part.split("=", 1)
                    directives[key.strip()] = value.strip()
                else:
                    directives[part] = True
            
            # Don't cache if client explicitly asks not to
            if "no-store" in directives:
                logger.debug(
                    f"[{context.request_id}] Request contains Cache-Control: no-store directive"
                )
                return False
            
            # Check for no-cache directive
            if "no-cache" in directives:
                logger.debug(
                    f"[{context.request_id}] Request contains Cache-Control: no-cache directive"
                )
                return False
            
            # Check Pragma: no-cache for HTTP/1.0 compatibility
            if "no-cache" in pragma.lower():
                logger.debug(
                    f"[{context.request_id}] Request contains Pragma: no-cache header"
                )
                return False
            
            # Check for Authorization header
            if "Authorization" in request.headers:
                logger.debug(
                    f"[{context.request_id}] Request contains Authorization header"
                )
                
                # Check if response explicitly allows caching
                if context.response and context.response.headers:
                    resp_cache_control = context.response.headers.get("Cache-Control", "")
                    resp_directives: Dict[str, Any] = {}
                    for part in resp_cache_control.split(","):
                        part = part.strip().lower()
                        if not part:
                            continue
                        if "=" in part:
                            key, value = part.split("=", 1)
                            resp_directives[key.strip()] = value.strip()
                        else:
                            resp_directives[part] = True
                    
                    # Per RFC 7234, a shared cache MUST NOT store a response to a
                    # request with an Authorization header field unless it has explicit
                    # freshness information or Cache-Control: public
                    cacheable_with_auth = (
                        "public" in resp_directives
                        or "max-age" in resp_directives
                        or "s-maxage" in resp_directives
                    )
                    
                    if not cacheable_with_auth:
                        logger.debug(
                            f"[{context.request_id}] Request contains Authorization header without "
                            f"response marking it as explicitly cacheable"
                        )
                        return False
                else:
                    # No response yet, so default to not cacheable for security
                    logger.debug(
                        f"[{context.request_id}] Request contains Authorization header "
                        f"but no response yet to check for cacheability"
                    )
                    return False
        
        # Check response headers if response exists
        if context.response:
            response_cache_control = context.response.headers.get("Cache-Control", "")
            resp_directives = {}
            for part in response_cache_control.split(","):
                part = part.strip().lower()
                if not part:
                    continue
                if "=" in part:
                    key, value = part.split("=", 1)
                    resp_directives[key.strip()] = value.strip()
                else:
                    resp_directives[part] = True
            
            # Don't cache responses with no-store
            if "no-store" in resp_directives:
                logger.debug(
                    f"[{context.request_id}] Response contains Cache-Control: no-store directive"
                )
                return False
            
            # For no-cache, we can still store but must revalidate before use
            # Since we don't support revalidation yet, treat as uncacheable
            if "no-cache" in resp_directives:
                logger.debug(
                    f"[{context.request_id}] Response contains Cache-Control: no-cache directive"
                )
                return False
            
            # Don't cache private responses in shared cache
            if "private" in resp_directives:
                logger.debug(
                    f"[{context.request_id}] Response contains Cache-Control: private directive"
                )
                return False
            
            # Check Vary header
            vary = context.response.headers.get("Vary", "")
            if vary:
                vary_fields = [field.strip().lower() for field in vary.split(",")]
                
                # Vary: * means each request is unique
                if "*" in vary_fields:
                    logger.debug(
                        f"[{context.request_id}] Response contains Vary: * header"
                    )
                    return False
            
            # Status code check
            status_code = context.response.status_code
            
            # Handle 304 Not Modified (should not be cached separately)
            if status_code == 304:
                logger.debug(
                    f"[{context.request_id}] Status 304 Not Modified should not be cached separately"
                )
                return False
            
            # Only cache cacheable by default status codes
            cacheable_by_default = (
                (200 <= status_code < 300)  # 2xx Success
                or status_code == 404  # 404 Not Found
            )
            
            if not cacheable_by_default:
                if not self.cache_non_success_responses:
                    logger.debug(
                        f"[{context.request_id}] Non-cacheable status code ({status_code}) "
                        f"and cache_non_success_responses=False"
                    )
                    return False
                
                # Even with cache_non_success_responses=True, we need explicit freshness
                has_explicit_freshness = (
                    "max-age" in resp_directives or "s-maxage" in resp_directives
                )
                
                if not has_explicit_freshness:
                    logger.debug(
                        f"[{context.request_id}] Non-cacheable status code ({status_code}) "
                        f"without explicit freshness information in Cache-Control"
                    )
                    return False
        
        # If we made it here, the request/response is cacheable
        return True
    
    def _get_cache_ttl(self, response: Response) -> int:
        """Determine TTL from response headers or default based on RFC 7234.
        
        Args:
            response: The HTTP response
            
        Returns:
            The TTL in seconds (0 means do not cache)
        """
        # Skip header processing if configured not to respect cache control
        if not self.respect_cache_control:
            return self.default_ttl
        
        # Track presence of Cache-Control
        has_cache_control = False
        
        # Check for Cache-Control header
        cache_control = response.headers.get("Cache-Control", "")
        if cache_control:
            has_cache_control = True
        
        # Parse Cache-Control directives
        directives: Dict[str, Any] = {}
        for part in cache_control.split(","):
            part = part.strip().lower()
            if not part:
                continue
            
            if "=" in part:
                key, value = part.split("=", 1)
                directives[key.strip()] = value.strip()
            else:
                directives[part] = True
        
        # Check for caching prevention directives
        if "no-store" in directives:
            logger.debug("Cache-Control: no-store directive prevents caching")
            return 0
        
        if "no-cache" in directives:
            logger.debug("Cache-Control: no-cache directive requires validation, not caching")
            return 0
        
        if "private" in directives:
            logger.debug("Cache-Control: private directive prevents shared caching")
            return 0
        
        # Check for s-maxage (shared cache) directive first
        if "s-maxage" in directives:
            try:
                ttl = int(directives["s-maxage"])
                if ttl <= 0:
                    logger.debug(f"Cache-Control: s-maxage={ttl} indicates no caching")
                    return 0
                logger.debug(f"Using Cache-Control: s-maxage directive: {ttl}s")
                return ttl
            except (ValueError, TypeError) as e:
                logger.warning(f"Invalid s-maxage value: {directives['s-maxage']}: {e}")
        
        # Check for max-age directive
        if "max-age" in directives:
            try:
                ttl = int(directives["max-age"])
                if ttl <= 0:
                    logger.debug(f"Cache-Control: max-age={ttl} indicates no caching")
                    return 0
                logger.debug(f"Using Cache-Control: max-age directive: {ttl}s")
                return ttl
            except (ValueError, TypeError) as e:
                logger.warning(f"Invalid max-age value: {directives['max-age']}: {e}")
        
        # Use default TTL
        logger.debug(f"No explicit freshness information, using default TTL: {self.default_ttl}s")
        return self.default_ttl
    
    def _vary_headers_match(self, request: Request, cached_response: Response) -> bool:
        """Check if request headers match the Vary conditions in cached response.
        
        Args:
            request: The current request
            cached_response: The cached response with potential Vary header
            
        Returns:
            True if request headers match Vary conditions, False otherwise
        """
        # If we're not respecting vary headers, always match
        if not self.cache_vary_headers:
            return True
        
        # Extract the Vary header value
        vary = cached_response.headers.get("Vary", "")
        if not vary:
            return True
        
        # Parse the Vary header into a list of fields
        vary_fields = [field.strip().lower() for field in vary.split(",") if field.strip()]
        
        # If "*" is in Vary, never match (each request is unique)
        if "*" in vary_fields:
            logger.debug(f"Vary header contains '*', indicating each request is unique")
            return False
        
        # Filter out connection-specific headers
        filtered_vary_fields = [
            field for field in vary_fields if field not in self.non_varying_headers
        ]
        vary_fields = filtered_vary_fields
        
        # Check cached_response for original request headers
        if not hasattr(cached_response, "request") or not cached_response.request:
            logger.warning("Cached response missing original request, can't verify Vary")
            return False
        
        # Get original and current request headers
        original_headers = cached_response.request.headers or {}
        current_headers = request.headers or {}
        
        # Skip vary checking if no fields to compare
        if not vary_fields:
            return True
        
        # Check each header in Vary
        for header in vary_fields:
            if not header:
                continue
            
            # Get values from both requests, defaulting to empty string
            original_value = ""
            current_value = ""
            
            # Find case-insensitive header match
            for k, v in original_headers.items():
                if k.lower() == header:
                    original_value = v
                    break
            
            for k, v in current_headers.items():
                if k.lower() == header:
                    current_value = v
                    break
            
            # For standard headers that affect content negotiation
            if header in self.standard_vary_headers:
                # For simplicity in this implementation, we just do exact matching
                # A more complete implementation would handle quality values and wildcards
                if original_value != current_value:
                    logger.debug(
                        f"Vary header mismatch for {header}: "
                        f"original='{original_value}' vs current='{current_value}'"
                    )
                    return False
            
            # For non-standard headers, exact match is required
            elif original_value != current_value:
                logger.debug(
                    f"Vary header mismatch for {header}: "
                    f"original='{original_value}' vs current='{current_value}'"
                )
                return False
        
        # All Vary headers matched
        return True
    
    async def shutdown(self) -> None:
        """Clean up resources used by the middleware.
        
        This method is called when the middleware is being removed or when the
        application is shutting down. It closes the cache backend connection
        and performs any other necessary cleanup operations.
        """
        # Close the cache backend
        await self.cache_backend.close()