from dataclasses import dataclass, field
from typing import List


@dataclass
class CacheStrategyConfig:
    """
    Runtime tuning knobs for :class:`DefaultCacheStrategy`.

    Parameters
    ----------
    default_ttl : int, default ``300``
        Fallback TTL in seconds when no explicit header-driven value exists.
    cachable_methods : list[str], default ``["GET", "HEAD"]``
        HTTP methods considered cacheable.
    excluded_paths : list[str]
        Regex patterns; matching URLs bypass the cache entirely.
    cache_non_success_responses : bool, default ``False``
        Whether to store responses with non-2xx status codes.
    """

    default_ttl: int = 300
    cachable_methods: List[str] = field(default_factory=list)
    excluded_paths: List[str] = field(default_factory=list)
    cache_non_success_responses: bool = False

    def __post_init__(self):
        if not self.cachable_methods:
            self.cachable_methods = ["GET", "HEAD"]
        self.cachable_methods = [method.upper() for method in self.cachable_methods]
