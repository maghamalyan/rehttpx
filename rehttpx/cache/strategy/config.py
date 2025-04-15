from dataclasses import dataclass, field
from typing import List


@dataclass
class CacheStrategyConfig:
    """
    Configuration for cache strategy policies (separated from CacheConfig).

    Attributes:
        default_ttl: Default time-to-live in seconds for cached responses
        excluded_paths: List of path patterns that should not be cached
        cache_non_success_responses: Whether to cache non-success (non-2xx) responses
    """

    default_ttl: int = 300
    cachable_methods: List[str] = field(default_factory=list)
    excluded_paths: List[str] = field(default_factory=list)
    cache_non_success_responses: bool = False

    def __post_init__(self):
        if not self.cachable_methods:
            self.cachable_methods = ["GET", "HEAD"]
        self.cachable_methods = [method.upper() for method in self.cachable_methods]
