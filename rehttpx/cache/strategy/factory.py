"""Factory resolving :class:`CacheStrategy` from configuration."""

from .interface import CacheStrategy
from .config import CacheStrategyConfig
from .default import DefaultCacheStrategy


def from_config(config: CacheStrategyConfig | None) -> CacheStrategy:
    """Return a :class:`CacheStrategy` instance (default implementation)."""
    return DefaultCacheStrategy(config)
