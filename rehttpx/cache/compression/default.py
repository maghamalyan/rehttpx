"""
Default cache compression strategy (zlib).

This module implements :class:`DefaultCacheCompressionStrategy`, the
reference compression strategy shipped with *rehttpx*.  It leverages Python
stdlib :pymod:`zlib` to compress/decompress cached response bodies.

Behaviour
---------
• Compresses only if payload size ≥ ``config.min_size``.
• After compression, verifies *effectiveness*: ``len(comp) / len(orig)`` must
  be < ``config.min_compression_ratio``.  Otherwise original data is kept.
• Recognises zlib signatures before attempting decompression.

Example
~~~~~~~
>>> from rehttpx.cache.compression.default import DefaultCacheCompressionStrategy
>>> from rehttpx.cache.compression.config import CacheCompressionConfig
>>> strategy = DefaultCacheCompressionStrategy(CacheCompressionConfig(min_size=512))
"""

import zlib
from typing import Optional
from rehttpx.logging import get_logger
from .interface import CacheCompressionStrategy
from .config import CacheCompressionConfig

logger = get_logger(__name__)


class DefaultCacheCompressionStrategy(CacheCompressionStrategy):
    """Zlib implementation of :class:`CacheCompressionStrategy`.

    The strategy skips compression for small payloads and ensures the
    resulting size reduction meets the *minimum compression ratio*.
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
        """Compress data if thresholds are met.

        Returns compressed bytes or the original data if:
        • Payload is below :pyattr:`config.min_size`
        • Compression ratio is not sufficient
        • zlib raises an exception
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
            if len(compressed) / len(data) >= self.config.min_compression_ratio:
                logger.debug(
                    "Compression not effective",
                    extra={
                        "event": "compress_ineffective",
                        "orig_size": len(data),
                        "compressed_size": len(compressed),
                        "min_compression_ratio": self.config.min_compression_ratio,
                    },
                )
                return data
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
        """Decompress zlib-compressed data if recognised.

        Falls back to returning *data* unchanged on signature mismatch or
        decompression errors.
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
