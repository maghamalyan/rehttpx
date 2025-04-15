"""
Default implementation of the cache key builder protocol.

This module provides a default implementation for generating cache keys based on
HTTP request properties. It follows common caching practices by including
appropriate components of the request in the key.
"""

import hashlib
import json
from typing import List, Optional
from urllib.parse import parse_qsl, urlparse

from ...client import Request
from .interface import CacheKeyBuilder
from .config import KeyBuilderConfig


class DefaultCacheKeyBuilder(CacheKeyBuilder):
    """Default implementation of CacheKeyBuilder protocol.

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
        """
        self.config = config or KeyBuilderConfig()

    def __call__(self, request: Request) -> str:
        """Generate a cache key for a request.

        Args:
            request: The request to generate a cache key for

        Returns:
            A string cache key (MD5 hash)
        """
        # Parse URL components
        parsed_url = urlparse(str(request.url))

        # Start with method
        key_parts: List[str] = [request.method]

        # Add URL components
        if self.config.include_scheme_authority:
            if self.config.normalize_query:
                # For normalized URLs, just include the scheme, netloc, and path
                # We'll handle query parameters separately and consistently below
                scheme_netloc_path = (
                    f"{parsed_url.scheme}://{parsed_url.netloc}{parsed_url.path}"
                )
                key_parts.append(scheme_netloc_path)
            else:
                # Include the complete URL as-is (preserving query param order)
                key_parts.append(request.url_str)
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
                    url_part += f"?{query}"
                key_parts.append(url_part)

        # Handle query parameters
        combined_params = {}
        # Get parameters from URL query string
        url_params_list = parse_qsl(parsed_url.query, keep_blank_values=True)
        url_params_dict = dict(url_params_list) if url_params_list else {}

        # Combine with explicit request params if any
        if request.params:
            combined_params.update(request.params)
        combined_params.update(url_params_dict)

        if combined_params:
            if self.config.normalize_query:
                # Ensure consistent ordering by sorting
                sorted_params = sorted(combined_params.items())
                key_parts.append(json.dumps(sorted_params))
            else:
                # Without normalization, use the original order
                if request.params:
                    key_parts.append(json.dumps(list(request.params.items())))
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
        return hashlib.md5(key_str.encode("utf-8")).hexdigest()
