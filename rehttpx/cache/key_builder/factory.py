"""Factory helper resolving :class:`CacheKeyBuilder` from config objects."""

from .interface import CacheKeyBuilder
from .config import KeyBuilderConfig
from .default import DefaultCacheKeyBuilder


def from_config(config: KeyBuilderConfig | None) -> CacheKeyBuilder:
    """Instantiate key builder. Defaults to :class:`DefaultCacheKeyBuilder`."""
    return DefaultCacheKeyBuilder(config)
