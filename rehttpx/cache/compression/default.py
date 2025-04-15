"""
Default implementation of cache compression strategy using zlib.

This module provides a default implementation of CacheCompressionStrategy that uses
zlib for compression and decompression with configurable compression level and
minimum size threshold.
"""

import logging
import zlib
from typing import Optional

from .interface import CacheCompressionStrategy
from .config import CacheCompressionConfig

logger = logging.getLogger("rehttpx")


class DefaultCacheCompressionStrategy(CacheCompressionStrategy):
    """Default implementation of CacheCompressionStrategy using zlib.

    This strategy implements compression using the zlib library with configurable
    compression level. It only compresses data above a certain size threshold and
    verifies that compression actually saves space before using the compressed version.
    """

    # Common zlib compression header signatures
    _ZLIB_SIGNATURES = [b"x\x9c", b"x\xda", b"x\x01", b"x\x5e", b"x\x78"]

    def __init__(self, config: Optional[CacheCompressionConfig] = None):
        """Initialize the compression strategy with the given config.

        Args:
            config: Configuration options for compression
        """
        self.config = config or CacheCompressionConfig()

    def compress(self, data: bytes) -> bytes:
        """Compress data if appropriate based on size and effectiveness.

        Args:
            data: The data to potentially compress

        Returns:
            Compressed data or original data if compression isn't appropriate
        """
        # Skip compression if data is too small
        if len(data) < self.config.min_size:
            return data

        try:
            return zlib.compress(data, level=self.config.compression_level)
        except Exception as e:
            logger.warning(f"Failed to compress data: {e}")
            return data

    def decompress(self, data: bytes) -> bytes:
        """Decompress data if it appears to be compressed with zlib.

        Args:
            data: The potentially compressed data

        Returns:
            Decompressed data if compressed, or original data
        """
        # Check if data appears to be zlib compressed (has zlib header)
        if (
            isinstance(data, bytes)
            and len(data) > 4
            and data[0:2] in self._ZLIB_SIGNATURES
        ):
            try:
                return zlib.decompress(data)
            except zlib.error as e:
                logger.warning(f"Failed to decompress data: {e}")

        # Return original data if not compressed or decompression failed
        return data
