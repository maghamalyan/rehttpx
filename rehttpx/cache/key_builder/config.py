"""
Configuration objects for cache *key builders*.

Adjust these parameters to influence how unique a cache entry is.  *Broader*
keys (fewer request attributes) yield higher hit-rates but risk serving stale
responses if the omitted attributes matter to the server.

Security Note: Be cautious when including sensitive information in cache keys,
as this may inadvertently expose that information to unauthorized parties.

Example
-------
Only include path+query and HTTP method::

    >>> from rehttpx.cache.key_builder import KeyBuilderConfig, DefaultCacheKeyBuilder
    >>> cfg = KeyBuilderConfig(include_scheme_authority=False, include_headers=False, include_body=False)
    >>> builder = DefaultCacheKeyBuilder(cfg)
"""

from dataclasses import dataclass, field
from typing import List, Optional


@dataclass
class KeyBuilderConfig:
    """
    Configuration options for cache key builders.

    This class defines all the parameters that control how cache keys are generated,
    enabling consistent and customizable key building behavior.

    Attributes:
        include_headers: Whether to include headers in the key.
            Default: False
            Examples: True, False
            Note: When True, request headers influence the cache key. Increases specificity
            but may reduce hit rate if headers vary frequently.

        cache_headers: List of specific headers to include in the key.
            Default: None (include all headers when include_headers=True)
            Examples: ["Accept", "Accept-Language", "User-Agent"]
            Note: Only these headers will be included in the cache key when include_headers=True.

        normalize_query: Whether to sort and normalize query parameters.
            Default: True
            Examples: True, False
            Note: When True, query parameters are sorted to ensure consistent cache keys
            regardless of parameter order in the URL.

        include_scheme_authority: Whether to include scheme and authority in the key.
            Default: True
            Examples: True, False
            Note: When True, the full URL including protocol and domain is used in the cache key.
            When False, only the path and query are used.

        include_body: Whether to include request body in the key (for POST/PUT).
            Default: True
            Examples: True, False
            Note: When True, the hash of the request body is included in the cache key for
            methods like POST, PUT that have a body.

    Security Note: Be cautious when including sensitive information in cache keys,
    as this may inadvertently expose that information to unauthorized parties.
    """

    include_headers: bool = field(default=False)
    cache_headers: Optional[List[str]] = field(default=None)
    normalize_query: bool = field(default=True)
    include_scheme_authority: bool = field(default=True)
    include_body: bool = field(default=True)

    def __post_init__(self):
        """Validate and normalize configuration values."""
        # Normalize cache_headers to lowercase for case-insensitive matching
        if self.cache_headers is not None:
            self.cache_headers = [h.lower() for h in self.cache_headers]
