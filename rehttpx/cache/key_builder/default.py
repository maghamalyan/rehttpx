"""
Default implementation of the cache key builder protocol.

This module provides a default implementation for generating cache keys based on
HTTP request properties. It follows common caching practices by including
appropriate components of the request in the key.
"""

import hashlib
import json
from typing import List, Optional, TYPE_CHECKING

from .interface import CacheKeyBuilder
from .config import KeyBuilderConfig
from rehttpx.logging import get_logger

logger = get_logger(__name__)

if TYPE_CHECKING:
    from rehttpx.request import Request


class DefaultCacheKeyBuilder(CacheKeyBuilder):
    """Default implementation of :class:`CacheKeyBuilder`.

    Security
    ~~~~~~~~
    Be mindful when `include_body=True` or `include_headers=True` — sensitive
    tokens may leak into cache metadata (though not into the value itself).

    Generates cache keys based on request method, URL, query parameters,
    and optionally headers and body content. The keys are MD5 hashes of
    these components joined together.

    The behavior is controlled by KeyBuilderConfig which allows you to:
    - Include or exclude headers
    - Include specific headers only
    - Normalize query parameters
    - Include or exclude scheme and authority
    - Include or exclude request body

    Attributes:
        config: Configuration for key generation behavior
    """

    def __init__(self, config: Optional[KeyBuilderConfig] = None):
        """Initialize the default cache key builder.

        Args:
            config: Configuration for key generation behavior. If None, uses defaults.
                :class:`KeyBuilderConfig` parameters:
                - include_scheme_authority (bool): Include scheme and authority in the cache key.
                - normalize_query (bool): Normalize query parameters in the cache key.
                - include_headers (bool): Include headers in the cache key.
                - cache_headers (list): List of headers to include in the cache key.
                - include_body (bool): Include request body in the cache key.
        """
        self.config = config or KeyBuilderConfig()

    def __call__(self, request: "Request") -> str:
        """Generate a cache key for a request.

        Args:
            request: The request to generate a cache key for

        Returns:
            A string cache key (MD5 hash)
        """
        # Parse URL components
        parsed_url = request.url

        # Start with method
        key_parts: List[str] = [request.method]

        # Add URL components
        if self.config.include_scheme_authority:
            if self.config.normalize_query:
                # For normalized URLs, just include the scheme, netloc, and path
                # We'll handle query parameters separately and consistently below
                scheme_netloc_path = f"{parsed_url.scheme}://{parsed_url.netloc.decode('ascii')}{parsed_url.path}"
                key_parts.append(scheme_netloc_path)
            else:
                # Include the complete URL as-is (preserving query param order)
                key_parts.append(str(request.url))
        else:
            # Include only the path (query will be handled separately for normalization)
            path = parsed_url.path or "/"
            if self.config.normalize_query:
                key_parts.append(path)
            else:
                # Include query as-is if not normalizing
                query = parsed_url.query
                url_part = path
                if query:
                    url_part += f"?{query.decode('ascii')}"
                key_parts.append(url_part)

        # Handle query parameters
        # Get parameters from URL query string
        url_params_list = list(parsed_url.params.items())
        if self.config.normalize_query:
            url_params_list = sorted(url_params_list)

        if url_params_list:
            key_parts.append(json.dumps(url_params_list))

        # Handle request headers
        if self.config.include_headers and request.headers:
            if self.config.cache_headers:
                headers_to_include = {
                    k: v
                    for k, v in request.headers.items()
                    if k.lower() in self.config.cache_headers
                }
                if headers_to_include:
                    sorted_headers = sorted(headers_to_include.items())
                    key_parts.append(json.dumps(sorted_headers))
            else:
                sorted_headers = sorted(request.headers.items())
                key_parts.append(json.dumps(sorted_headers))

        # Handle request body - only if configured to include it
        if self.config.include_body and request.content and len(request.content) > 0:
            if isinstance(request.content, bytes):
                body_hash = hashlib.md5(request.content).hexdigest()
                key_parts.append(f"body_hash:{body_hash}")
            else:
                body_hash = hashlib.md5(
                    str(request.content).encode("utf-8")
                ).hexdigest()
                key_parts.append(f"body_hash:{body_hash}")

        # Join parts and create hash
        key_str = ":".join(key_parts)
        key_hash = hashlib.md5(key_str.encode("utf-8")).hexdigest()

        logger.debug(
            "Cache key generated",
            extra={
                "event": "cache_key_generated",
                "hash": key_hash,
                "method": request.method,
            },
        )

        return key_hash
