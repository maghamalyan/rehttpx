"""
Configuration for the default cache compression strategy.

This module provides configuration classes for the default zlib-based
cache compression strategy.
"""

from dataclasses import dataclass, field


@dataclass
class CacheCompressionConfig:
    """Configuration for the DefaultCacheCompressionStrategy.

    Attributes:
        compression_level: zlib compression level (1-9)
            Default: 6
            Range: 1-9 (1 = fastest, 9 = best compression)

        min_size: Minimum data size in bytes to apply compression
            Default: 1024 bytes (1KB)
            Data smaller than this will not be compressed
    """

    compression_level: int = field(default=6)
    min_size: int = field(default=1024)

    def __post_init__(self):
        """Validate configuration values."""
        if self.compression_level < 1 or self.compression_level > 9:
            raise ValueError(
                f"compression_level must be between 1 and 9, got {self.compression_level}"
            )

        if self.min_size < 0:
            raise ValueError(f"min_size must be non-negative, got {self.min_size}")
