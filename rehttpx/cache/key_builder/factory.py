from .interface import CacheKeyBuilder
from .config import KeyBuilderConfig
from .default import DefaultCacheKeyBuilder


def from_config(config: KeyBuilderConfig) -> CacheKeyBuilder:
    return DefaultCacheKeyBuilder(config)
