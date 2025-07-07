"""Factory helper for cache compression strategies.

Currently returns :class:`DefaultCacheCompressionStrategy` for any provided
configuration (or *None* for defaults).  This indirection allows future
introduction of alternative algorithms without changing calling code.
"""

from .interface import CacheCompressionStrategy
from .config import CacheCompressionConfig
from .default import DefaultCacheCompressionStrategy


def from_config(config: CacheCompressionConfig | None) -> CacheCompressionStrategy:
    """Instantiate a compression strategy from configuration.

    Passing *None* yields a strategy initialised with default settings.
    """
    return DefaultCacheCompressionStrategy(config)
