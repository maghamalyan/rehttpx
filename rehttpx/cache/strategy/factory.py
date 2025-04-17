from .interface import CacheStrategy
from .config import CacheStrategyConfig
from .default import DefaultCacheStrategy


def from_config(config: CacheStrategyConfig) -> CacheStrategy:
    return DefaultCacheStrategy(config)
