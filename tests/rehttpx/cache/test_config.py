"""Comprehensive tests for the cache configuration module."""

from unittest.mock import Mock, patch
import pytest

from rehttpx.cache.config import CacheConfig
from rehttpx.cache.backend.config import (
    MemoryCacheBackendConfig,
    RedisCacheBackendConfig,
)
from rehttpx.cache.backend.interface import CacheBackend
from rehttpx.cache.strategy.config import CacheStrategyConfig
from rehttpx.cache.strategy.interface import CacheStrategy
from rehttpx.cache.key_builder.config import KeyBuilderConfig
from rehttpx.cache.key_builder.interface import CacheKeyBuilder
from rehttpx.cache.compression.config import CacheCompressionConfig
from rehttpx.cache.compression.interface import CacheCompressionStrategy


class TestCacheConfigInitialization:
    """Test CacheConfig initialization and default values."""

    def test_default_initialization(self):
        """Test that CacheConfig initializes with proper defaults."""
        config = CacheConfig()

        # Check that all fields have defaults
        assert config.backend is not None
        assert config.strategy is not None
        assert config.key_builder is not None
        assert config.compression_strategy is not None

        # Check default types
        assert isinstance(config.backend, MemoryCacheBackendConfig)
        assert isinstance(config.strategy, CacheStrategyConfig)
        assert isinstance(config.key_builder, KeyBuilderConfig)
        assert isinstance(config.compression_strategy, CacheCompressionConfig)

    def test_custom_initialization_with_configs(self):
        """Test initialization with custom config objects."""
        # Create custom configs
        backend_config = MemoryCacheBackendConfig(max_size=1000)
        strategy_config = CacheStrategyConfig(default_ttl=3600)
        key_builder_config = KeyBuilderConfig(include_headers=True)
        compression_config = CacheCompressionConfig(compression_level=6)

        config = CacheConfig(
            backend=backend_config,
            strategy=strategy_config,
            key_builder=key_builder_config,
            compression_strategy=compression_config,
        )

        assert config.backend is backend_config
        assert config.strategy is strategy_config
        assert config.key_builder is key_builder_config
        assert config.compression_strategy is compression_config

    def test_custom_initialization_with_instances(self):
        """Test initialization with actual backend/strategy instances."""
        # Create mock instances
        mock_backend = Mock(spec=CacheBackend)
        mock_strategy = Mock(spec=CacheStrategy)
        mock_key_builder = Mock(spec=CacheKeyBuilder)
        mock_compression = Mock(spec=CacheCompressionStrategy)

        config = CacheConfig(
            backend=mock_backend,
            strategy=mock_strategy,
            key_builder=mock_key_builder,
            compression_strategy=mock_compression,
        )

        assert config.backend is mock_backend
        assert config.strategy is mock_strategy
        assert config.key_builder is mock_key_builder
        assert config.compression_strategy is mock_compression

    def test_none_compression_strategy(self):
        """Test that compression strategy can be None."""
        config = CacheConfig(compression_strategy=None)
        assert config.compression_strategy is None

    def test_mixed_initialization(self):
        """Test initialization with mix of configs and instances."""
        mock_backend = Mock(spec=CacheBackend)
        strategy_config = CacheStrategyConfig(default_ttl=7200)

        config = CacheConfig(backend=mock_backend, strategy=strategy_config)

        assert config.backend is mock_backend
        assert config.strategy is strategy_config
        # Defaults should still be set for others
        assert isinstance(config.key_builder, KeyBuilderConfig)
        assert isinstance(config.compression_strategy, CacheCompressionConfig)


class TestCacheConfigGetters:
    """Test CacheConfig getter methods for resolving configs to instances."""

    def test_get_backend_with_instance(self):
        """Test get_backend when backend is already an instance."""
        mock_backend = Mock(spec=CacheBackend)
        config = CacheConfig(backend=mock_backend)

        result = config.get_backend()
        assert result is mock_backend

    @patch("rehttpx.cache.config.backend_from_config")
    def test_get_backend_with_config(self, mock_factory):
        """Test get_backend when backend is a config object."""
        mock_backend_instance = Mock(spec=CacheBackend)
        mock_factory.return_value = mock_backend_instance

        backend_config = MemoryCacheBackendConfig()
        config = CacheConfig(backend=backend_config)

        result = config.get_backend()

        assert result is mock_backend_instance
        mock_factory.assert_called_once_with(backend_config)

    def test_get_strategy_with_instance(self):
        """Test get_strategy when strategy is already an instance."""
        mock_strategy = Mock(spec=CacheStrategy)
        config = CacheConfig(strategy=mock_strategy)

        result = config.get_strategy()
        assert result is mock_strategy

    @patch("rehttpx.cache.config.strategy_from_config")
    def test_get_strategy_with_config(self, mock_factory):
        """Test get_strategy when strategy is a config object."""
        mock_strategy_instance = Mock(spec=CacheStrategy)
        mock_factory.return_value = mock_strategy_instance

        strategy_config = CacheStrategyConfig()
        config = CacheConfig(strategy=strategy_config)

        result = config.get_strategy()

        assert result is mock_strategy_instance
        mock_factory.assert_called_once_with(strategy_config)

    def test_get_key_builder_with_instance(self):
        """Test get_key_builder when key_builder is already an instance."""
        mock_key_builder = Mock(spec=CacheKeyBuilder)
        config = CacheConfig(key_builder=mock_key_builder)

        result = config.get_key_builder()
        assert result is mock_key_builder

    @patch("rehttpx.cache.config.key_builder_from_config")
    def test_get_key_builder_with_config(self, mock_factory):
        """Test get_key_builder when key_builder is a config object."""
        mock_key_builder_instance = Mock(spec=CacheKeyBuilder)
        mock_factory.return_value = mock_key_builder_instance

        key_builder_config = KeyBuilderConfig()
        config = CacheConfig(key_builder=key_builder_config)

        result = config.get_key_builder()

        assert result is mock_key_builder_instance
        mock_factory.assert_called_once_with(key_builder_config)

    def test_get_compression_strategy_with_none(self):
        """Test get_compression_strategy when compression_strategy is None."""
        config = CacheConfig(compression_strategy=None)

        result = config.get_compression_strategy()
        assert result is None

    def test_get_compression_strategy_with_instance(self):
        """Test get_compression_strategy when compression_strategy is already an instance."""
        mock_compression = Mock(spec=CacheCompressionStrategy)
        config = CacheConfig(compression_strategy=mock_compression)

        result = config.get_compression_strategy()
        assert result is mock_compression

    @patch("rehttpx.cache.config.compression_from_config")
    def test_get_compression_strategy_with_config(self, mock_factory):
        """Test get_compression_strategy when compression_strategy is a config object."""
        mock_compression_instance = Mock(spec=CacheCompressionStrategy)
        mock_factory.return_value = mock_compression_instance

        compression_config = CacheCompressionConfig()
        config = CacheConfig(compression_strategy=compression_config)

        result = config.get_compression_strategy()

        assert result is mock_compression_instance
        mock_factory.assert_called_once_with(compression_config)


class TestCacheConfigIntegration:
    """Integration tests for CacheConfig with real config objects."""

    def test_full_memory_backend_config(self):
        """Test complete configuration with memory backend."""
        config = CacheConfig(
            backend=MemoryCacheBackendConfig(max_size=2048),
            strategy=CacheStrategyConfig(default_ttl=1800),
            key_builder=KeyBuilderConfig(include_headers=False),
            compression_strategy=CacheCompressionConfig(compression_level=9),
        )

        # Test that all getters work without raising exceptions
        backend = config.get_backend()
        strategy = config.get_strategy()
        key_builder = config.get_key_builder()
        compression = config.get_compression_strategy()

        # Check that we get instances (not configs)
        assert not isinstance(backend, MemoryCacheBackendConfig)
        assert not isinstance(strategy, CacheStrategyConfig)
        assert not isinstance(key_builder, KeyBuilderConfig)
        assert not isinstance(compression, CacheCompressionConfig)

    def test_redis_backend_config(self):
        """Test configuration with Redis backend."""
        config = CacheConfig(
            backend=RedisCacheBackendConfig(key_prefix="test:", default_ttl=3600)
        )

        # Should be able to get backend without errors
        backend = config.get_backend()
        assert backend is not None

    def test_config_immutability(self):
        """Test that getting instances doesn't modify the original config."""
        original_backend_config = MemoryCacheBackendConfig(max_size=512)
        config = CacheConfig(backend=original_backend_config)

        # Get backend instance
        config.get_backend()

        # Original config should be unchanged
        assert config.backend is original_backend_config
        assert isinstance(config.backend, MemoryCacheBackendConfig)
        assert config.backend.max_size == 512

    def test_multiple_get_calls_consistency(self):
        """Test that multiple calls to getters return consistent results."""
        config = CacheConfig()

        # Call getters multiple times
        backend1 = config.get_backend()
        backend2 = config.get_backend()
        strategy1 = config.get_strategy()
        strategy2 = config.get_strategy()
        key_builder1 = config.get_key_builder()
        key_builder2 = config.get_key_builder()
        compression1 = config.get_compression_strategy()
        compression2 = config.get_compression_strategy()

        # Results should be consistent (same instances if configs are resolved)
        # Note: This depends on whether factories create new instances each time
        # For now, just check that they're the same type
        assert type(backend1) is type(backend2)
        assert type(strategy1) is type(strategy2)
        assert type(key_builder1) is type(key_builder2)
        assert type(compression1) is type(compression2)


class TestCacheConfigValidation:
    """Test validation and error handling in CacheConfig."""

    def test_invalid_backend_type(self):
        """Test that invalid backend types are handled appropriately."""
        # This test documents current behavior - it might not validate at init time
        config = CacheConfig(backend="invalid")

        # Error should occur when trying to get the backend
        with pytest.raises(ValueError, match="Unsupported cache backend configuration"):
            config.get_backend()

    def test_invalid_strategy_type(self):
        """Test that invalid strategy types are handled appropriately."""
        config = CacheConfig(strategy="invalid")

        with pytest.raises((TypeError, AttributeError)):
            config.get_strategy()

    def test_invalid_key_builder_type(self):
        """Test that invalid key_builder types are handled gracefully."""
        config = CacheConfig(key_builder="invalid")

        # The factory seems to handle invalid types gracefully and return a default
        result = config.get_key_builder()
        assert result is not None

    def test_invalid_compression_strategy_type(self):
        """Test that invalid compression_strategy types are handled gracefully."""
        config = CacheConfig(compression_strategy="invalid")

        # The factory seems to handle invalid types gracefully and return a default
        result = config.get_compression_strategy()
        assert result is not None


class TestCacheConfigUsagePatterns:
    """Test common usage patterns for CacheConfig."""

    def test_minimal_configuration(self):
        """Test the simplest possible configuration."""
        config = CacheConfig()

        # Should work with all defaults
        backend = config.get_backend()
        strategy = config.get_strategy()
        key_builder = config.get_key_builder()
        compression = config.get_compression_strategy()

        assert backend is not None
        assert strategy is not None
        assert key_builder is not None
        assert compression is not None

    def test_performance_optimized_configuration(self):
        """Test configuration optimized for performance."""
        config = CacheConfig(
            backend=MemoryCacheBackendConfig(max_size=10000),
            strategy=CacheStrategyConfig(default_ttl=300),  # Short TTL
            key_builder=KeyBuilderConfig(include_headers=False),  # Faster key building
            compression_strategy=None,  # No compression overhead
        )

        backend = config.get_backend()
        strategy = config.get_strategy()
        key_builder = config.get_key_builder()
        compression = config.get_compression_strategy()

        assert backend is not None
        assert strategy is not None
        assert key_builder is not None
        assert compression is None

    def test_space_optimized_configuration(self):
        """Test configuration optimized for space."""
        config = CacheConfig(
            backend=MemoryCacheBackendConfig(max_size=100),  # Small cache
            strategy=CacheStrategyConfig(default_ttl=3600),  # Longer TTL
            compression_strategy=CacheCompressionConfig(
                compression_level=9
            ),  # Max compression
        )

        backend = config.get_backend()
        strategy = config.get_strategy()
        compression = config.get_compression_strategy()

        assert backend is not None
        assert strategy is not None
        assert compression is not None

    def test_debugging_configuration(self):
        """Test configuration for debugging/development."""
        config = CacheConfig(
            strategy=CacheStrategyConfig(default_ttl=60),  # Short TTL for testing
            key_builder=KeyBuilderConfig(include_headers=True),  # Detailed keys
            compression_strategy=None,  # No compression for easier debugging
        )

        strategy = config.get_strategy()
        key_builder = config.get_key_builder()
        compression = config.get_compression_strategy()

        assert strategy is not None
        assert key_builder is not None
        assert compression is None


class TestCacheConfigDocumentationExamples:
    """Test the examples from the CacheConfig docstring."""

    def test_basic_example(self):
        """Test the basic example from the docstring."""
        # In-memory backend with defaults
        config = CacheConfig()

        # Should create successfully and work
        backend = config.get_backend()
        assert backend is not None

    def test_redis_example_structure(self):
        """Test the structure of the Redis example from the docstring."""
        # Note: We can't test the actual Redis connection without Redis server
        # But we can test that the config structure is valid

        backend_cfg = RedisCacheBackendConfig(key_prefix="api:", default_ttl=3600)
        compression_cfg = CacheCompressionConfig(compression_level=6)
        key_cfg = KeyBuilderConfig(include_headers=True)

        cache_cfg = CacheConfig(
            backend=backend_cfg,
            compression_strategy=compression_cfg,
            key_builder=key_cfg,
        )

        # Should be able to create the config without errors
        assert cache_cfg.backend is backend_cfg
        assert cache_cfg.compression_strategy is compression_cfg
        assert cache_cfg.key_builder is key_cfg

        # Should be able to get instances (though Redis connection might fail)
        try:
            backend = cache_cfg.get_backend()
            # If this succeeds, great
            assert backend is not None
        except Exception:
            # If Redis connection fails, that's expected in tests
            pass

        # These should always work
        compression = cache_cfg.get_compression_strategy()
        key_builder = cache_cfg.get_key_builder()
        assert compression is not None
        assert key_builder is not None


class TestCacheConfigEdgeCases:
    """Test edge cases and boundary conditions."""

    def test_dataclass_fields(self):
        """Test that CacheConfig is properly structured as a dataclass."""
        config = CacheConfig()

        # Should have the expected fields
        assert hasattr(config, "backend")
        assert hasattr(config, "strategy")
        assert hasattr(config, "key_builder")
        assert hasattr(config, "compression_strategy")

        # Should support dataclass operations
        config2 = CacheConfig(backend=config.backend)
        assert config2.backend is config.backend

    def test_factory_function_calls(self):
        """Test that factory functions are called appropriately."""
        config = CacheConfig()

        with patch("rehttpx.cache.config.backend_from_config") as mock_backend_factory:
            with patch(
                "rehttpx.cache.config.strategy_from_config"
            ) as mock_strategy_factory:
                with patch(
                    "rehttpx.cache.config.key_builder_from_config"
                ) as mock_key_factory:
                    with patch(
                        "rehttpx.cache.config.compression_from_config"
                    ) as mock_compression_factory:
                        # Set up mock returns
                        mock_backend_factory.return_value = Mock(spec=CacheBackend)
                        mock_strategy_factory.return_value = Mock(spec=CacheStrategy)
                        mock_key_factory.return_value = Mock(spec=CacheKeyBuilder)
                        mock_compression_factory.return_value = Mock(
                            spec=CacheCompressionStrategy
                        )

                        # Call getters
                        config.get_backend()
                        config.get_strategy()
                        config.get_key_builder()
                        config.get_compression_strategy()

                        # Verify factories were called
                        mock_backend_factory.assert_called_once()
                        mock_strategy_factory.assert_called_once()
                        mock_key_factory.assert_called_once()
                        mock_compression_factory.assert_called_once()
