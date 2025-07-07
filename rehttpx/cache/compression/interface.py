"""
Protocol definition for cache compression strategies.

Strategies decide **whether and how** to compress cached payloads.  They are
hot-swappable via dependency injection in :py:class:`rehttpx.cache.CacheMiddleware`.

This module defines the protocol interface that all cache compression strategies must implement.
Strategies determine how to compress and decompress cache data based on internal criteria.
"""

from typing import Protocol, runtime_checkable


@runtime_checkable
class CacheCompressionStrategy(Protocol):
    """Protocol defining the interface for cache compression strategies.

    Cache compression strategies handle the compression and decompression of cached data.
    The strategy is responsible for determining when to apply compression and how to
    recognize compressed data for decompression.

    Implementations of this protocol can encapsulate different compression algorithms,
    compression levels, and internal policies for when to apply compression.
    """

    def compress(self, data: bytes) -> bytes:
        """Compress the provided data if appropriate.

        Implementations typically honour configuration thresholds such as
        :pyattr:`~rehttpx.cache.compression.config.CacheCompressionConfig.min_size`
        and *compression effectiveness* (compressed/original ratio) before
        returning compressed output.

        Args:
            data: The data to potentially compress

        Returns:
            Compressed data or original data if compression isn't appropriate
        """
        ...

    def decompress(self, data: bytes) -> bytes:
        """Decompress the provided data if it appears to be compressed.

        The strategy should detect if the data is compressed using its algorithm
        and decompress accordingly. If the data is not compressed, it should be
        returned as-is.

        Args:
            data: The potentially compressed data

        Returns:
            Decompressed data or original data if not compressed
        """
        ...
