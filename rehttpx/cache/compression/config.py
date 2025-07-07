"""
Configuration objects for cache compression strategies.

Currently only :class:`CacheCompressionConfig` is provided, used by the
default zlib-based strategy.  Future strategies may accept their own config
objects but should keep a superset of these common fields when possible.
"""

from dataclasses import dataclass, field


@dataclass
class CacheCompressionConfig:
    """Settings for :class:`~rehttpx.cache.compression.default.DefaultCacheCompressionStrategy`.

    Parameters
    ----------
    compression_level : int, default ``6``
        Standard zlib compression level from *1* (fast) to *9* (best
        compression).
    min_size : int, default ``1024``
        Payloads smaller than this threshold (in **bytes**) are stored
        uncompressed to avoid overhead.
    min_compression_ratio : float, default ``0.9``
        The compressed size divided by the original size must be lower than
        this ratio to accept the compressed variant.  A value of ``1.0``
        disables the effectiveness check.

    Example
    -------
    >>> from rehttpx.cache.compression.config import CacheCompressionConfig
    >>> cfg = CacheCompressionConfig(compression_level=4, min_size=2048)
    """

    compression_level: int = field(default=6)
    min_size: int = field(default=1024)
    min_compression_ratio: float = field(default=0.9)

    def __post_init__(self):
        """Validate configuration values."""
        if not 1 <= self.compression_level <= 9:
            raise ValueError(
                "compression_level must be between 1 and 9, got"
                f" {self.compression_level}"
            )

        if self.min_size < 0:
            raise ValueError(f"min_size must be non-negative, got {self.min_size}")

        if not 0 < self.min_compression_ratio <= 1:
            raise ValueError(
                "min_compression_ratio must be in the range (0, 1], got"
                f" {self.min_compression_ratio}"
            )
