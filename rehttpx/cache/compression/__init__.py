"""
Cache compression module for rehttpx.

This module provides implementations for compressing and decompressing cached HTTP responses
to reduce memory and storage usage. It implements a strategy pattern for pluggable compression
algorithms and policies.

Usage:
    # Using the default compression strategy
    from rehttpx.cache.compression import DefaultCacheCompressionStrategy

    compression_strategy = DefaultCacheCompressionStrategy()

    # For custom compression configuration
    from rehttpx.cache.compression import DefaultCacheCompressionStrategy
    from rehttpx.cache.compression.config import DefaultCacheCompressionConfig

    config = DefaultCacheCompressionConfig(
        compression_level=6,
        min_size=1024,
        min_compression_ratio=0.9
    )
    compression_strategy = DefaultCacheCompressionStrategy(config)
"""

from .interface import CacheCompressionStrategy
from .default import DefaultCacheCompressionStrategy
from .config import CacheCompressionConfig

__all__ = [
    "CacheCompressionStrategy",
    "DefaultCacheCompressionStrategy",
    "CacheCompressionConfig",
]
