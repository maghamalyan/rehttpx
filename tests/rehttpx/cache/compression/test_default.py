"""
Tests for the DefaultCacheCompressionStrategy
"""

from rehttpx.cache.compression import DefaultCacheCompressionStrategy
from rehttpx.cache.compression.config import CacheCompressionConfig


def test_compress_small_data():
    """Test compression strategy with data smaller than min_size."""
    strategy = DefaultCacheCompressionStrategy(CacheCompressionConfig(min_size=100))

    # Data smaller than min_size should not be compressed
    small_data = b"small data"
    assert len(small_data) < 100
    compressed = strategy.compress(small_data)

    # Should return original data unchanged
    assert compressed == small_data


def test_compress_compressible_data():
    """Test compression strategy with compressible data."""
    strategy = DefaultCacheCompressionStrategy(
        CacheCompressionConfig(
            min_size=10,  # Set low to ensure compression is attempted
        )
    )

    # Repeated data is highly compressible
    compressible_data = b"a" * 10000
    compressed = strategy.compress(compressible_data)

    # Should be compressed (significantly smaller)
    assert len(compressed) < len(compressible_data)
    assert len(compressed) < len(compressible_data) * 0.9  # At least 10% smaller


def test_decompress_uncompressed_data():
    """Test decompression with data that was never compressed."""
    strategy = DefaultCacheCompressionStrategy()

    original_data = b"This data was never compressed"
    decompressed = strategy.decompress(original_data)

    # Should return original data unchanged
    assert decompressed == original_data


def test_decompress_compressed_data():
    """Test decompression with previously compressed data."""
    strategy = DefaultCacheCompressionStrategy(CacheCompressionConfig(min_size=10))

    # Create highly compressible data
    original_data = b"a" * 10000

    # Compress the data
    compressed = strategy.compress(original_data)

    # Verify it was actually compressed
    assert len(compressed) < len(original_data)

    # Now decompress it
    decompressed = strategy.decompress(compressed)

    # Should match the original data
    assert decompressed == original_data


def test_decompress_invalid_data():
    """Test decompression with invalid compressed data."""
    strategy = DefaultCacheCompressionStrategy()

    # Create data that looks like zlib header but is invalid
    invalid_data = b"x\x9c" + b"invalid compressed data"

    # Should return original data on error
    decompressed = strategy.decompress(invalid_data)
    assert decompressed == invalid_data
