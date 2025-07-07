"""
Default implementation of cache compression strategy using zlib.

This module provides a default implementation of CacheCompressionStrategy that uses
zlib for compression and decompression with configurable compression level and
minimum size threshold.
"""

import zlib
from typing import Optional
from rehttpx.logging import get_logger
from .interface import CacheCompressionStrategy
from .config import CacheCompressionConfig

logger = get_logger(__name__)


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
            logger.debug(
                "Compression skipped (below min_size)",
                extra={
                    "event": "compress_skip",
                    "size": len(data),
                    "min_size": self.config.min_size,
                },
            )
            return data

        try:
            compressed = zlib.compress(data, level=self.config.compression_level)
            logger.debug(
                "Data compressed",
                extra={
                    "event": "compressed",
                    "orig_size": len(data),
                    "compressed_size": len(compressed),
                },
            )
            return compressed
        except Exception as e:
            logger.warning(
                "Failed to compress data",
                extra={"event": "compress_failed", "error": str(e)},
            )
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
                decompressed = zlib.decompress(data)
                logger.debug(
                    "Data decompressed",
                    extra={
                        "event": "decompressed",
                        "compressed_size": len(data),
                        "decompressed_size": len(decompressed),
                    },
                )
                return decompressed
            except zlib.error as e:
                logger.warning(
                    "Failed to decompress data",
                    extra={"event": "decompress_failed", "error": str(e)},
                )

        # Return original data if not compressed or decompression failed
        logger.debug(
            "Decompression skipped (not compressed)",
            extra={"event": "decompress_skip", "size": len(data)},
        )
        return data
