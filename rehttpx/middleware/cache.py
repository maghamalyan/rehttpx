"""
Cache middleware for storing and retrieving HTTP responses.

This module provides a middleware component that implements HTTP response caching.
It can store responses in various cache backends (memory, Redis, etc.) and retrieve
them for subsequent identical requests, reducing network traffic and improving
performance.

The middleware follows HTTP caching standards (RFC 7234), respecting Cache-Control,
Vary, and Expires headers from responses. It provides configurable caching behavior including:
- Per-path exclusions
- Custom TTL defaults
- Customizable cache key generation with header selection
- Compression options for cached responses
- Support for different cache backends

Cached responses are served directly from the cache without making network requests
when possible, with proper cache control directive handling.

References:
- RFC 7234 (HTTP Caching): https://tools.ietf.org/html/rfc7234
- RFC 7231 (HTTP Semantics): https://tools.ietf.org/html/rfc7231
"""

import email.utils
import hashlib
import logging
import re
import time
import json
import zlib
from pickle import loads, dumps
from typing import List, Dict, Optional, Any

from .. import logging as http_logging
from .context import RequestContext
from ..client import Request, Response
from ..cache.base import CacheBackend
from ..config import CacheConfig
from ..metrics import MetricKeys
from .base import Middleware

logger = logging.getLogger("rehttpx")


def get_cache_key(
    request: Request,
    include_headers: bool = False,
    include_body: bool = False,
    cache_headers: Optional[List[str]] = None,
    normalize_query: bool = True,
    include_scheme_authority: bool = True,
) -> str:
    """Generate a cache key for a request.

    Args:
        request: The request to generate a cache key for
        include_headers: Whether to include headers in the key (default: False)
        include_body: Whether to include request body in the key (default: False)
        cache_headers: List of specific headers to include in the key (default: None)
            Only used if include_headers is True
        normalize_query: Whether to sort and normalize query parameters (default: True)
        include_scheme_authority: Whether to include scheme and authority in the key (default: True)
            When False, only the path and query are included, which can be useful for APIs
            that might be accessed via different domains but return the same data

    Returns:
        A string cache key

    This function generates a unique cache key for a request based on its method, URL,
    and optionally its headers and body content. The key is designed to identify
    requests that should share the same cached response, following RFC 7234 principles
    for cache key generation.

    The cache key generation follows these principles:
    1. Methods are case-sensitive (GET != get)
    2. URLs are normalized according to RFC 3986
    3. Query parameters are sorted to ensure consistency
    4. Headers (when included) can be filtered to only those that affect caching
    5. Binary body content is properly handled by hashing
    6. The resulting key is hashed to ensure reasonable length and uniqueness

    Example:
        ```python
        request = Request(method="GET", url="https://api.example.com/items?id=123")
        key = get_cache_key(request)  # Basic key

        # Include specific headers that affect the response
        key = get_cache_key(
            request,
            include_headers=True,
            cache_headers=["Accept", "Accept-Language"]
        )

        # Normalize across domains (only use path and query)
        key = get_cache_key(
            request,
            include_scheme_authority=False
        )
        ```

    References:
        - RFC 7234 (HTTP Caching): https://tools.ietf.org/html/rfc7234
        - RFC 3986 (URI): https://tools.ietf.org/html/rfc3986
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
    # Get parameters from URL query string (preserve order with parse_qsl)
    url_params_list = parse_qsl(parsed_url.query, keep_blank_values=True)
    if url_params_list:
        # Use list of tuples for url params to preserve order
        combined_params.update(
            dict(url_params_list)
        )  # Convert to dict for update logic

    request_params_list = []
    if request.params:
        # Use request.params which should preserve order (Python 3.7+)
        # Update combined_params dict (overwriting duplicates from URL query)
        combined_params.update(request.params)
        # Also store as list for potential non-normalized use
        request_params_list = list(request.params.items())

    # Only add parameter part to key if there are parameters
    if combined_params:
        if normalize_query:
            # Sort params by key to ensure consistent keys when normalized
            sorted_params = sorted(combined_params.items())
            key_parts.append(json.dumps(sorted_params))
        else:
            # Use parameters preserving original order as much as possible
            # Prioritize request.params order if it was provided
            if request_params_list:
                key_parts.append(json.dumps(request_params_list))
            # Otherwise, use the order from the URL query string
            elif url_params_list:
                key_parts.append(json.dumps(url_params_list))

    # Handle request headers
    if include_headers and request.headers:
        # If specific headers are provided, only include those
        if cache_headers:
            # Convert cache_headers to lowercase for case-insensitive matching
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
            # Include all headers
            sorted_headers = sorted(request.headers.items())
            key_parts.append(json.dumps(sorted_headers))

    # Handle request body
    if include_body and request.content is not None and len(request.content) > 0:
        # For binary content, use a hash of the content instead of the full content
        if isinstance(request.content, bytes):
            body_hash = hashlib.md5(request.content).hexdigest()
            key_parts.append(f"body_hash:{body_hash}")
        else:
            # For string content, hash it as well for consistency
            body_hash = hashlib.md5(str(request.content).encode("utf-8")).hexdigest()
            key_parts.append(f"body_hash:{body_hash}")

    # Join parts and create hash
    key_str = ":".join(key_parts)
    return hashlib.md5(key_str.encode("utf-8")).hexdigest()


class CacheMiddleware(Middleware):
    """Middleware for caching HTTP responses.

    This middleware implements HTTP response caching according to RFC 7234. It stores
    responses in a configured cache backend and serves them for subsequent matching
    requests without making network requests.

    Features:
    - Standards-compliant HTTP caching (RFC 7234)
    - Configurable cache key generation
    - Support for Vary header handling
    - Response compression
    - Multiple cache backends
    - Cache control directive handling
    - Metrics collection

    The middleware respects cache control directives from both requests and responses,
    and implements proper Vary header handling to ensure correct cache hits.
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
        self.compression_level = getattr(
            config, "compression_level", 6
        )  # Default zlib compression level
        self.compression_min_size = getattr(
            config, "compression_min_size", 1024
        )  # Min bytes for compression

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

        # Standard headers that affect caching (RFC 7231)
        self.standard_vary_headers = {
            "accept",
            "accept-language",
            "accept-encoding",
            "accept-charset",
            "user-agent",
            "origin",
        }

        # Standard headers that shouldn't vary caching, generally used for connection mgmt
        self.non_varying_headers = {
            "connection",
            "keep-alive",
            "proxy-connection",
            "transfer-encoding",
            "te",  # codespell:ignore te
            "trailer",
            "proxy-authorization",
            "proxy-authenticate",
            "upgrade",
            "content-length",
            "content-range",
        }

    async def process_request(self, context: RequestContext) -> RequestContext:
        """Check cache for matching response and short-circuit if found.

        This method implements the cache lookup logic according to RFC 7234. It:
        1. Checks if the request is cacheable
        2. Generates a cache key using configured key parameters
        3. Looks up the response in the cache backend
        4. If found, decompresses if necessary and deserializes the response
        5. Verifies the Vary header conditions are met
        6. Sets the response and metrics on the context on a cache hit

        Args:
            context: The request context

        Returns:
            The (possibly modified) request context
        """
        # Skip for non-cacheable requests
        if not self._is_cacheable(context):
            return context

        # Generate cache key - pass configuration to the key builder
        # if it's the default one that supports these parameters
        if self.key_builder == get_cache_key:
            cache_key = self.key_builder(
                context.request,
                include_headers=self.include_headers,
                cache_headers=self.cache_headers,
                normalize_query=self.normalize_query,
                include_scheme_authority=self.include_scheme_authority,
            )
        else:
            # Custom key builder might not accept our parameters
            cache_key = self.key_builder(context.request)

        # Try to get from cache
        cached_data = await self.cache_backend.get(cache_key)
        if cached_data:
            # Deserialize cached response
            try:
                # Handle compressed data if compression is enabled
                if (
                    self.compression_enabled
                    and isinstance(cached_data, bytes)
                    and len(cached_data) > 4
                ):
                    # Check if the data starts with the zlib header (x\x9c for level 6, x\xda for level 9, x\x01 for level 1)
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

                    # Don't use the cached response - continue with the request
                    return context

                # Cache hit - use the cached response
                context.response = response
                context.metrics.was_cached = True

                # Log cache hit with details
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

        return context

    async def process_response(self, context: RequestContext) -> RequestContext:
        """Cache successful responses if eligible.

        This method implements the cache storage logic according to RFC 7234. It:
        1. Checks if the response is eligible for caching
        2. Determines the appropriate TTL based on cache control headers
        3. Serializes and optionally compresses the response
        4. Stores the response in the cache backend

        Args:
            context: The request context containing the response

        Returns:
            The (unmodified) request context
        """
        if not context.response or context.error:
            return context

        # Skip if already from cache or not cacheable
        if context.metrics.was_cached or not self._is_cacheable(context):
            return context

        # Check if response is a success status, unless we're configured to cache error responses
        if not context.response.is_success and not self.cache_non_success_responses:
            return context

        # Determine TTL from headers or default
        ttl = self._get_cache_ttl(context.response)
        if ttl <= 0:
            return context

        # Generate cache key with appropriate parameters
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

        # Serialize and cache the response
        try:
            # First get the uncompressed size for logging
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
                    if (
                        compression_ratio > 0.95
                    ):  # If we saved less than 5%, not worth it
                        logger.debug(
                            f"[{context.request_id}] Compression ineffective, using uncompressed data"
                        )
                        serialized = dumps(context.response)  # Reset to uncompressed
                except Exception as e:
                    logger.warning(
                        f"[{context.request_id}] Failed to compress response: {e}"
                    )
                    # Fallback to uncompressed on error
                    serialized = dumps(context.response)

            # Store in cache
            await self.cache_backend.set(cache_key, serialized, ttl)

            # Log caching details
            content_length = (
                len(context.response.content) if context.response.content else 0
            )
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

        return context

    def _is_cacheable(self, context: RequestContext) -> bool:
        """Check if a request is cacheable according to RFC 7234.

        This method determines whether a request/response should be cached based on:
        1. HTTP method (only GET and HEAD are cacheable by default)
        2. Excluded URL paths
        3. Cache-Control request headers (RFC 7234 Section 5.2)
        4. Authorization headers (RFC 7234 Section 3.2)
        5. Response Cache-Control directives (RFC 7234 Section 5.2)
        6. Vary header handling (RFC 7234 Section 4.1)
        7. Response status codes (RFC 7231 Section 6.1)
        8. Response status-specific cacheability (304, 206, etc.)

        Args:
            context: The request context containing request and optional response

        Returns:
            True if the request/response is cacheable, False otherwise

        References:
            - RFC 7234 (HTTP Caching): https://tools.ietf.org/html/rfc7234
            - RFC 7231 (HTTP Semantics): https://tools.ietf.org/html/rfc7231
            - RFC 7233 (Range Requests): https://tools.ietf.org/html/rfc7233
        """
        request = context.request

        # 1. Only cache certain methods (GET, HEAD are cacheable by default)
        # RFC 7231 Section 4.2.3 identifies these as "cacheable by default"
        if request.method not in ["GET", "HEAD"]:
            logger.debug(
                f"[{context.request_id}] Non-cacheable method: {request.method}"
            )
            return False

        # 2. Check excluded paths
        url = request.url
        for pattern in self._excluded_patterns:
            if pattern.search(url.unicode_string()):
                logger.debug(
                    f"[{context.request_id}] URL matches excluded pattern: {pattern.pattern}"
                )
                return False

        # 3. Check for cache control headers in the request
        if request.headers:
            cache_control = request.headers.get("Cache-Control", "")
            pragma = request.headers.get("Pragma", "")

            # Parse Cache-Control directives properly
            directives: Dict[str, Any] = {}
            for part in cache_control.split(","):
                part = part.strip().lower()
                if not part:
                    continue

                # Handle key=value directives
                if "=" in part:
                    key, value = part.split("=", 1)
                    directives[key.strip()] = value.strip()
                else:
                    # Handle flag directives
                    directives[part] = True

            # 3.1 Don't cache if client explicitly asks not to (RFC 7234 Section 5.2)
            if "no-store" in directives:
                logger.debug(
                    f"[{context.request_id}] Request contains Cache-Control: no-store directive"
                )
                return False

            # 3.2 Check for no-cache directive (must revalidate before using cached response)
            # Since we don't yet support revalidation, treat as uncacheable
            if "no-cache" in directives:
                logger.debug(
                    f"[{context.request_id}] Request contains Cache-Control: no-cache directive"
                )
                return False

            # 3.3 Also check Pragma: no-cache (for HTTP/1.0 compatibility)
            if "no-cache" in pragma.lower():
                logger.debug(
                    f"[{context.request_id}] Request contains Pragma: no-cache header"
                )
                return False

            # 3.4 Check for Authorization header (RFC 7234 Section 3.2)
            # Responses with Authorization are not cacheable unless explicitly allowed
            if "Authorization" in request.headers:
                # Check if the request has an Authorization header
                logger.debug(
                    f"[{context.request_id}] Request contains Authorization header"
                )

                # Check if response explicitly allows caching
                if context.response and context.response.headers:
                    resp_cache_control = context.response.headers.get(
                        "Cache-Control", ""
                    )
                    resp_directives: Dict[str, Any] = {}
                    for part in resp_cache_control.split(","):
                        part = part.strip().lower()
                        if not part:
                            continue
                        # Handle key=value directives
                        if "=" in part:
                            key, value = part.split("=", 1)
                            resp_directives[key.strip()] = value.strip()
                        else:
                            # Handle flag directives
                            resp_directives[part] = True

                    # Per RFC 7234 Section 3.2, a shared cache MUST NOT store a response
                    # to a request with an Authorization header field unless:
                    # 1. it has explicit freshness information (Cache-Control: max-age=N or s-maxage=N)
                    # 2. it has Cache-Control: public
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
                    # No response yet, so we can't tell if it's cacheable with Authorization
                    # Default to not cacheable for security
                    logger.debug(
                        f"[{context.request_id}] Request contains Authorization header "
                        f"but no response yet to check for cacheability"
                    )
                    return False

        # 4. If we have a response already, check its headers too
        if context.response:
            response_cache_control = context.response.headers.get("Cache-Control", "")
            resp_directives = {}
            for part in response_cache_control.split(","):
                part = part.strip().lower()
                if not part:
                    continue
                # Handle key=value directives
                if "=" in part:
                    key, value = part.split("=", 1)
                    resp_directives[key.strip()] = value.strip()
                else:
                    # Handle flag directives
                    resp_directives[part] = True

            # 4.1 Don't cache responses that shouldn't be cached
            if "no-store" in resp_directives:
                logger.debug(
                    f"[{context.request_id}] Response contains Cache-Control: no-store directive"
                )
                return False

            # 4.2 For no-cache, we can still store it but must revalidate before use
            # Since we don't yet support revalidation, treat no-cache as uncacheable
            if "no-cache" in resp_directives:
                logger.debug(
                    f"[{context.request_id}] Response contains Cache-Control: no-cache directive"
                )
                return False

            # 4.3 Don't cache private responses in shared cache
            # RFC 7234 Section 3.2: "A shared cache MUST NOT store a response to a request with an
            # Authorization header field."
            if "private" in resp_directives:
                logger.debug(
                    f"[{context.request_id}] Response contains Cache-Control: private directive"
                )
                return False

            # 4.4 Check Vary header - complex responses might not be suitable for simple caching
            vary = context.response.headers.get("Vary", "")
            if vary:
                vary_fields = [field.strip().lower() for field in vary.split(",")]

                # 4.4.1 Vary: * means each request is unique (RFC 7231 Section 7.1.4)
                if "*" in vary_fields:
                    logger.debug(
                        f"[{context.request_id}] Response contains Vary: * header"
                    )
                    return False

                # 4.4.2 Check for complex Vary headers (many fields or connection-specific fields)
                complex_vary = len(vary_fields) > 5  # Arbitrary threshold for "complex"
                connection_vary = any(
                    field in self.non_varying_headers for field in vary_fields
                )

                if complex_vary:
                    logger.debug(
                        f"[{context.request_id}] Response contains complex Vary header "
                        f"with {len(vary_fields)} fields"
                    )
                    # We no longer reject complex Vary headers entirely, but log for debugging

                if connection_vary:
                    logger.debug(
                        f"[{context.request_id}] Response contains Vary header with connection-specific fields"
                    )
                    # We no longer reject connection-specific fields entirely, but log for debugging

            # 4.5 Status code check (RFC 7231 Section 6.1)
            # Handle special status codes according to RFCs
            status_code = context.response.status_code

            # 4.5.1 Handle 304 Not Modified (should not be cached separately)
            if status_code == 304:
                logger.debug(
                    f"[{context.request_id}] Status 304 Not Modified should not be cached separately"
                )
                return False

            # 4.5.2 Handle 206 Partial Content (requires special handling per RFC 7233)
            if status_code == 206:
                # Per RFC 7233 Section 4.1, a response to a Range request can be cached if:
                # - It contains a validator (ETag or Last-Modified)
                # - It contains a Content-Length header
                has_validator = (
                    "etag" in context.response.headers
                    or "last-modified" in context.response.headers
                )
                has_content_length = "content-length" in context.response.headers

                if not (has_validator and has_content_length):
                    logger.debug(
                        f"[{context.request_id}] Status 206 Partial Content missing required "
                        f"validators or Content-Length for caching"
                    )
                    return False

            # 4.5.3 Only cache successful responses by default (200-299, 304, 404)
            # RFC 7231 Section 6.1 defines "cacheable by default" status codes
            cacheable_by_default = (
                (200 <= status_code < 300)  # 2xx Success
                or status_code == 404  # 404 Not Found is cacheable by default
            )

            if not cacheable_by_default:
                # Only cache non-success/non-default cacheable responses if:
                # 1. They're explicitly allowed via the cache_non_success_responses config
                # 2. They have explicit freshness info (max-age or s-maxage)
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

        This method calculates the time-to-live (TTL) for a cached response based on:
        1. Cache-Control: s-maxage directive (for shared caches)
        2. Cache-Control: max-age directive
        3. Cache-Control: immutable directive (extended TTL)
        4. Expires header
        5. Heuristic freshness if enabled (based on Last-Modified)
        6. Default TTL from configuration

        Args:
            response: The HTTP response

        Returns:
            The TTL in seconds (0 means do not cache)

        References:
            - RFC 7234 Section 4.2 (Freshness): https://tools.ietf.org/html/rfc7234#section-4.2
            - RFC 7234 Section 5.2 (Cache-Control): https://tools.ietf.org/html/rfc7234#section-5.2
            - RFC 7234 Section 5.3 (Expires): https://tools.ietf.org/html/rfc7234#section-5.3
        """
        # Skip all header processing if configured not to respect cache control
        if not self.respect_cache_control:
            return self.default_ttl

        # Track presence of Cache-Control to correctly prioritize directives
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

            # Handle key=value directives
            if "=" in part:
                key, value = part.split("=", 1)
                directives[key.strip()] = value.strip()
            else:
                # Handle flag directives
                directives[part] = True

        # 1. Check for caching prevention directives
        if "no-store" in directives:
            logger.debug("Cache-Control: no-store directive prevents caching")
            return 0

        if "no-cache" in directives:
            # RFC 7234 Section 5.2.1.4: "no-cache" means the response must be validated before use
            # Since we don't support validation, treat it as uncacheable
            logger.debug(
                "Cache-Control: no-cache directive requires validation, not caching"
            )
            return 0

        if "private" in directives:
            # RFC 7234 Section 5.2.2.6: "private" responses should not be stored by shared caches
            logger.debug("Cache-Control: private directive prevents shared caching")
            return 0

        # 2. Check for s-maxage (shared cache) directive first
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
                # Fall through to other directives

        # 3. Check for max-age directive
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
                # Fall through to Expires

        # 4. Check for Expires header if we're configured to respect it
        # RFC 7234 Section 4.2.1: Cache-Control directives take precedence over Expires
        if self.respect_expires_header and (not has_cache_control or not directives):
            expires = response.headers.get("Expires")
            if expires:
                try:
                    # 4.1 Check for special case: Expires: 0 or -1 (common non-standard usage)
                    if expires == "0" or expires == "-1":
                        logger.debug("Found Expires: 0 or -1, not caching")
                        return 0

                    # 4.2 Check for obviously invalid date formats
                    if len(expires) < 5:  # Minimum valid date format length
                        logger.warning(
                            f"Invalid Expires header format (too short): '{expires}'"
                        )
                        # Fall through to default TTL
                    else:
                        # 4.3 Parse the HTTP date format
                        # RFC 7231 Section 7.1.1.1 defines date formats
                        expires_tuple = email.utils.parsedate_tz(expires)
                        if expires_tuple is None:
                            # Try more lenient RFC 850 and ANSI C format parsing
                            from http.cookiejar import http2time  # type: ignore[attr-defined]

                            try:
                                expires_timestamp = http2time(expires)
                                if expires_timestamp is None:
                                    logger.warning(
                                        f"Invalid Expires header format after lenient parsing: '{expires}'"
                                    )
                                    # Fall through to the next method
                                else:
                                    # Calculate TTL from the parsed timestamp
                                    current_timestamp = time.time()
                                    ttl = max(
                                        0, int(expires_timestamp - current_timestamp)
                                    )

                                    # Handle excessive TTLs
                                    if ttl > 31536000:  # 1 year in seconds
                                        logger.info(
                                            f"Expires header gives very long TTL ({ttl}s), "
                                            f"capping at 1 year"
                                        )
                                        ttl = 31536000

                                    if ttl <= 0:
                                        logger.debug(
                                            "Expires header is in the past, not caching"
                                        )
                                        return 0

                                    logger.debug(
                                        f"Calculated TTL from Expires header (lenient parsing): {ttl}s"
                                    )
                                    return ttl
                            except (ImportError, ValueError, TypeError) as e:
                                logger.warning(
                                    f"Error with lenient Expires parsing: {e}"
                                )
                                # Fall through to the next method
                        else:
                            # 4.4 Convert to timestamp
                            try:
                                expires_timestamp = email.utils.mktime_tz(expires_tuple)

                                # 4.5 Get current time with proper timezone handling
                                current_timestamp = time.time()

                                # 4.6 Calculate TTL (seconds from now)
                                ttl = max(0, int(expires_timestamp - current_timestamp))

                                # 4.7 Handle excessively long TTLs (more than 1 year)
                                if ttl > 31536000:  # 1 year in seconds
                                    logger.info(
                                        f"Expires header gives very long TTL ({ttl}s), "
                                        f"capping at 1 year"
                                    )
                                    ttl = 31536000

                                # 4.8 If the Expires header is in the past, don't cache
                                if ttl <= 0:
                                    logger.debug(
                                        "Expires header is in the past, not caching"
                                    )
                                    return 0

                                logger.debug(
                                    f"Calculated TTL from Expires header: {ttl}s"
                                )
                                return ttl
                            except (ValueError, TypeError, OverflowError) as e:
                                logger.warning(
                                    f"Error converting Expires timestamp: {e}"
                                )
                                # Fall through to the next method
                except Exception as e:
                    logger.warning(f"Error processing Expires header: {e}")

        # 5. Check for Cache-Control: immutable - can use a longer TTL for immutable content
        # The "immutable" directive is defined in the browser cache RFC draft
        # https://datatracker.ietf.org/doc/html/draft-ietf-httpbis-immutable-03
        if "immutable" in directives:
            logger.debug("Found Cache-Control: immutable, using extended TTL")
            # When immutable is set, we can use a longer TTL since the content won't change
            extended_ttl = (
                self.default_ttl * 2
            )  # Double the default TTL for immutable content
            return extended_ttl

        # 6. If Date and Last-Modified headers are present, we could use heuristic freshness
        # RFC 7234 Section 4.2.2: "A heuristic freshness lifetime SHOULD NOT be more than
        # some fraction of the time since the Last-Modified header field value"
        date_header = response.headers.get("Date")
        last_modified_header = response.headers.get("Last-Modified")

        if date_header and last_modified_header:
            try:
                # 6.1 Parse date headers - try standard RFC 7231 format first
                date_tuple = email.utils.parsedate_tz(date_header)
                last_modified_tuple = email.utils.parsedate_tz(last_modified_header)

                # 6.2 If standard parsing fails, try more lenient parsing for various formats
                if date_tuple is None or last_modified_tuple is None:
                    from http.cookiejar import http2time  # type: ignore[attr-defined]

                    try:
                        # Convert HTTP dates to timestamps
                        date_timestamp = http2time(date_header)
                        last_modified_timestamp = http2time(last_modified_header)

                        if (
                            date_timestamp is not None
                            and last_modified_timestamp is not None
                        ):
                            # Calculate age and apply heuristic freshness
                            response_age = date_timestamp - last_modified_timestamp

                            # RFC 7234 Section 4.2.2 suggests a reasonable heuristic
                            if response_age > 0:
                                # Use 10% of age if resource is at least a day old
                                # Use 24 hours if resource is less than a day old
                                if response_age >= 86400:  # 1 day in seconds
                                    heuristic_ttl = int(response_age * 0.1)
                                else:
                                    heuristic_ttl = min(86400, int(response_age))

                                # Cap at reasonable values
                                heuristic_ttl = max(
                                    300, min(heuristic_ttl, 86400)
                                )  # Between 5min and 1 day
                                logger.debug(
                                    f"Using heuristic TTL based on Last-Modified (lenient parsing): {heuristic_ttl}s"
                                )
                                return heuristic_ttl
                    except (ImportError, ValueError, TypeError) as e:
                        logger.debug(
                            f"Error with lenient date parsing for heuristic: {e}"
                        )

                # Continue with standard parsing if both values are available
                elif date_tuple and last_modified_tuple:
                    # 6.3 Convert to timestamps
                    date_timestamp = email.utils.mktime_tz(date_tuple)
                    last_modified_timestamp = email.utils.mktime_tz(last_modified_tuple)

                    # 6.4 Calculate age at time of response generation
                    response_age = date_timestamp - last_modified_timestamp

                    # 6.5 Apply heuristic freshness logic according to RFC 7234 Section 4.2.2
                    if response_age > 0:
                        # Use 10% of age if resource is at least a day old
                        # Use 24 hours if resource is less than a day old
                        if response_age >= 86400:  # 1 day in seconds
                            heuristic_ttl = int(response_age * 0.1)
                        else:
                            heuristic_ttl = min(86400, int(response_age))

                        # Cap to reasonable values
                        heuristic_ttl = max(
                            300, min(heuristic_ttl, 86400)
                        )  # Between 5min and 1 day

                        logger.debug(
                            f"Using heuristic TTL based on Last-Modified: {heuristic_ttl}s "
                            f"from {response_age}s age"
                        )
                        return heuristic_ttl
            except (ValueError, TypeError, OverflowError) as e:
                logger.debug(f"Error calculating heuristic freshness: {e}")

        # 7. If no cache directives found, use default TTL
        logger.debug(
            f"No explicit freshness information, using default TTL: {self.default_ttl}s"
        )
        return self.default_ttl

    def _vary_headers_match(self, request: Request, cached_response: Response) -> bool:
        """Check if request headers match the Vary conditions in cached response.

        The Vary header in a response indicates which request headers were used by
        the server to select the response. For a cached response to be valid, the
        current request must match the original request for all headers listed in Vary.

        This implements RFC 7234 section 4.1 (Freshness and the Vary Response Header)

        Args:
            request: The current request
            cached_response: The cached response with potential Vary header

        Returns:
            True if request headers match Vary conditions, False otherwise

        References:
            - RFC 7234 Section 4.1: https://tools.ietf.org/html/rfc7234#section-4.1
            - RFC 7231 Section 7.1.4: https://tools.ietf.org/html/rfc7231#section-7.1.4
        """
        # If we're not respecting vary headers or if vary was turned off, always match
        if not self.cache_vary_headers:
            return True

        # Extract the Vary header value
        vary = cached_response.headers.get("Vary", "")
        if not vary:
            # No Vary header = no special handling needed
            return True

        # Parse the Vary header into a list of fields
        vary_fields = [
            field.strip().lower() for field in vary.split(",") if field.strip()
        ]

        # If "*" is in Vary, never match (each request is unique)
        # RFC 7231 Section 7.1.4: "A Vary header field-value of '*' signals that anything about
        # the request might play a role in selecting the response representation."
        if "*" in vary_fields:
            logger.debug(
                f"[{request.id if hasattr(request, 'id') else 'Request'}] "
                f"Vary header contains '*', indicating each request is unique"
            )
            return False

        # Filter out connection-specific headers that shouldn't affect caching
        # RFC 7231 Section 7.1.4 indicates Vary applies to representational headers
        filtered_vary_fields = []
        for field in vary_fields:
            if field in self.non_varying_headers:
                logger.debug(
                    f"[{request.id if hasattr(request, 'id') else 'Request'}] "
                    f"Vary header contains connection-specific field '{field}', "
                    f"which shouldn't be used for caching decisions - ignoring it"
                )
            else:
                filtered_vary_fields.append(field)

        # Update vary_fields to only include relevant headers
        vary_fields = filtered_vary_fields

        # Check cached_response for original request headers
        if not hasattr(cached_response, "request") or not cached_response.request:
            logger.warning(
                f"[{request.id if hasattr(request, 'id') else 'Request'}] "
                f"Cached response missing original request, can't verify Vary"
            )
            return False

        # Get original request headers from the cached response
        original_headers = cached_response.request.headers or {}

        # Current request headers
        current_headers = request.headers or {}

        # Skip vary checking if no fields to compare
        if not vary_fields:
            return True

        # Check each header in Vary
        for header in vary_fields:
            if not header:
                continue

            # Get values from both requests, defaulting to empty string
            # Look for the header in case-insensitive way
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

            # Special handling for standard headers that affect content negotiation
            if header in self.standard_vary_headers:
                # Special handling for Accept-Encoding
                if header == "accept-encoding":
                    if not self._accept_encoding_compatible(
                        original_value, current_value
                    ):
                        logger.debug(
                            f"[{request.id if hasattr(request, 'id') else 'Request'}] "
                            f"Vary header mismatch for Accept-Encoding: "
                            f"original='{original_value}' vs current='{current_value}'"
                        )
                        return False

                # Special handling for Accept
                elif header == "accept":
                    if not self._accept_compatible(original_value, current_value):
                        logger.debug(
                            f"[{request.id if hasattr(request, 'id') else 'Request'}] "
                            f"Vary header mismatch for Accept: "
                            f"original='{original_value}' vs current='{current_value}'"
                        )
                        return False

                # Special handling for Accept-Language
                elif header == "accept-language":
                    if not self._accept_language_compatible(
                        original_value, current_value
                    ):
                        logger.debug(
                            f"[{request.id if hasattr(request, 'id') else 'Request'}] "
                            f"Vary header mismatch for Accept-Language: "
                            f"original='{original_value}' vs current='{current_value}'"
                        )
                        return False

                # For other standard headers, exact match is required
                elif original_value != current_value:
                    logger.debug(
                        f"[{request.id if hasattr(request, 'id') else 'Request'}] "
                        f"Vary header mismatch for {header}: "
                        f"original='{original_value}' vs current='{current_value}'"
                    )
                    return False

            # For non-standard headers, exact match is required
            elif original_value != current_value:
                logger.debug(
                    f"[{request.id if hasattr(request, 'id') else 'Request'}] "
                    f"Vary header mismatch for {header}: "
                    f"original='{original_value}' vs current='{current_value}'"
                )
                return False

        # All Vary headers matched
        return True

    def _accept_language_compatible(self, original: str, current: str) -> bool:
        """Check if Accept-Language headers are compatible.

        This implements RFC 7231 Section 5.3.5 language matching logic, which
        allows matching based on language ranges and quality values.

        Args:
            original: The original Accept-Language header
            current: The current Accept-Language header

        Returns:
            True if compatible, False otherwise

        References:
            - RFC 7231 Section 5.3.5: https://tools.ietf.org/html/rfc7231#section-5.3.5
        """
        # If they're identical, they're compatible
        if original == current:
            return True

        # If either is empty, consider it compatible with anything
        if not original or not current:
            return True

        # If either contains *, it's compatible with anything
        if "*" in original or "*" in current:
            return True

        # Parse the language tags from both headers, handling quality values
        def parse_languages(header: str) -> Dict[str, float]:
            result = {}
            for part in header.split(","):
                part = part.strip()
                if not part:
                    continue

                # Split by semicolon to get language tag and potential q-value
                lang_parts = part.split(";")
                lang_tag = lang_parts[0].strip().lower()

                # Default q-value is 1.0
                q_value = 1.0

                # Look for q parameter
                for param in lang_parts[1:]:
                    param = param.strip()
                    if param.startswith("q="):
                        try:
                            q_value = float(param[2:])
                        except ValueError:
                            pass  # Invalid q value, use default

                # Only include languages with non-zero q-value
                if q_value > 0:
                    result[lang_tag] = q_value

            return result

        original_langs = parse_languages(original)
        current_langs = parse_languages(current)

        # Check if the current request accepts at least one language from the original request
        for lang, _ in original_langs.items():
            # Check for exact match
            if lang in current_langs:
                return True

            # Check for primary language tag match (e.g., "en-US" and "en" are compatible)
            if "-" in lang:
                primary_lang = lang.split("-")[0]
                for current_lang in current_langs.keys():
                    if current_lang == primary_lang or current_lang.startswith(
                        f"{primary_lang}-"
                    ):
                        return True

        # No language matches found
        return False

    def _accept_encoding_compatible(self, original: str, current: str) -> bool:
        """Check if Accept-Encoding headers are compatible.

        This is a special case for Accept-Encoding header because a response
        encoded with gzip might be acceptable for a request that accepts gzip or *,
        but not vice versa.

        Args:
            original: The original Accept-Encoding header
            current: The current Accept-Encoding header

        Returns:
            True if compatible, False otherwise

        References:
            - RFC 7231 Section 5.3.4: https://tools.ietf.org/html/rfc7231#section-5.3.4
        """
        # If they're identical, they're compatible
        if original == current:
            return True

        # If either is empty, it's compatible with anything (implies any encoding is acceptable)
        if not original or not current:
            return True

        # If either is *, it's compatible with anything
        if original == "*" or current == "*":
            return True

        # Parse the encodings from both headers, handling quality values
        def parse_encodings(header: str) -> Dict[str, float]:
            result = {}
            for part in header.split(","):
                part = part.strip()
                if not part:
                    continue

                # Split by semicolon to get encoding and potential q-value
                encoding_parts = part.split(";")
                encoding = encoding_parts[0].strip().lower()

                # Default q-value is 1.0
                q_value = 1.0

                # Look for q parameter
                for param in encoding_parts[1:]:
                    param = param.strip()
                    if param.startswith("q="):
                        try:
                            q_value = float(param[2:])
                        except ValueError:
                            pass  # Invalid q value, use default

                # Only include encodings with non-zero q-value
                if q_value > 0:
                    result[encoding] = q_value

            return result

        original_encodings = parse_encodings(original)
        current_encodings = parse_encodings(current)

        # Check if all encodings in the original request are also in the current request
        for encoding, _ in original_encodings.items():
            if encoding not in current_encodings:
                return False

        return True

    def _accept_compatible(self, original: str, current: str) -> bool:
        """Check if Accept headers are compatible.

        This is a special case for Accept header to handle media type compatibility
        and quality values.

        Args:
            original: The original Accept header
            current: The current Accept header

        Returns:
            True if compatible, False otherwise

        References:
            - RFC 7231 Section 5.3.2: https://tools.ietf.org/html/rfc7231#section-5.3.2
        """
        # If they're identical, they're compatible
        if original == current:
            return True

        # If either is empty, it's compatible with anything
        if not original or not current:
            return True

        # If either is *, it's compatible with anything
        if original == "*/*" or current == "*/*":
            return True

        # Parse the media types from both headers, handling quality values
        def parse_media_types(header: str) -> Dict[str, float]:
            result = {}
            for part in header.split(","):
                part = part.strip()
                if not part:
                    continue

                # Split by semicolon to get media type and potential q-value
                media_parts = part.split(";")
                media_type = media_parts[0].strip().lower()

                # Default q-value is 1.0
                q_value = 1.0

                # Look for q parameter
                for param in media_parts[1:]:
                    param = param.strip()
                    if param.startswith("q="):
                        try:
                            q_value = float(param[2:])
                        except ValueError:
                            pass  # Invalid q value, use default

                # Only include media types with non-zero q-value
                if q_value > 0:
                    result[media_type] = q_value

            return result

        original_types = parse_media_types(original)
        current_types = parse_media_types(current)

        # Check if the current request accepts the media types from the original request
        # We need to consider type/subtype and wildcards
        for orig_type, _ in original_types.items():
            # Direct match
            if orig_type in current_types:
                continue

            # Check for wildcards like image/* matching image/jpeg
            if "/" in orig_type:
                orig_main_type = orig_type.split("/")[0]
                wildcard_type = f"{orig_main_type}/*"

                if wildcard_type in current_types:
                    continue

            # No match found for this media type
            return False

        return True

    async def close_backend(self) -> None:
        """Close the cache backend."""
        await self.cache_backend.close()
