from .interface import CacheCompressionStrategy
from .config import CacheCompressionConfig
from .default import DefaultCacheCompressionStrategy


def from_config(config: CacheCompressionConfig) -> CacheCompressionStrategy:
    return DefaultCacheCompressionStrategy(config)
