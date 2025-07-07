"""Comprehensive tests for backoff factory module."""

import pytest

from rehttpx.retry.backoff.factory import from_config
from rehttpx.retry.backoff.config import (
    FixedBackOffConfig,
    LinearBackOffConfig,
    RandomUniformBackOffConfig,
    ExponentialBackOffConfig,
)
from rehttpx.retry.backoff.backoff import (
    FixedBackOff,
    LinearBackOff,
    RandomUniformBackOff,
    ExponentialBackOff,
)
from rehttpx.retry.backoff.interface import BackOff


class TestBackoffFactory:
    """Test backoff factory functionality."""

    def test_from_config_with_fixed_backoff_config(self):
        """Test that FixedBackOffConfig creates FixedBackOff instance."""
        config = FixedBackOffConfig(base_delay=2.0, jitter=(0.1, 0.3))
        backoff = from_config(config)

        assert isinstance(backoff, FixedBackOff)
        assert backoff._base_delay == 2.0
        assert backoff._jitter == (0.1, 0.3)

    def test_from_config_with_linear_backoff_config(self):
        """Test that LinearBackOffConfig creates LinearBackOff instance."""
        config = LinearBackOffConfig(
            base_delay=1.0, step=0.5, max=10.0, jitter=(0.0, 0.2)
        )
        backoff = from_config(config)

        assert isinstance(backoff, LinearBackOff)
        assert backoff._base_delay == 1.0
        assert backoff._step == 0.5
        assert backoff._max == 10.0
        assert backoff._jitter == (0.0, 0.2)

    def test_from_config_with_random_uniform_backoff_config(self):
        """Test that RandomUniformBackOffConfig creates RandomUniformBackOff instance."""
        config = RandomUniformBackOffConfig(
            base_delay=0.5, min_delay=1.0, max_delay=5.0
        )
        backoff = from_config(config)

        assert isinstance(backoff, RandomUniformBackOff)
        assert backoff._base_delay == 0.5
        assert backoff._min_delay == 1.0
        assert backoff._max_delay == 5.0

    def test_from_config_with_exponential_backoff_config(self):
        """Test that ExponentialBackOffConfig creates ExponentialBackOff instance."""
        config = ExponentialBackOffConfig(
            base_delay=1.0, base=2.0, max=60.0, jitter=(0.1, 0.5)
        )
        backoff = from_config(config)

        assert isinstance(backoff, ExponentialBackOff)
        assert backoff._base_delay == 1.0
        assert backoff._base == 2.0
        assert backoff._max == 60.0
        assert backoff._jitter == (0.1, 0.5)

    def test_from_config_with_unsupported_config_raises_error(self):
        """Test that unsupported config types raise ValueError."""

        # Create a mock config that doesn't match any supported types
        class UnsupportedConfig:
            pass

        unsupported_config = UnsupportedConfig()

        with pytest.raises(ValueError, match="Unsupported backoff configuration"):
            from_config(unsupported_config)

    def test_from_config_returns_backoff_protocol_compatible_objects(self):
        """Test that all created backoffs implement BackOff protocol."""
        configs = [
            FixedBackOffConfig(base_delay=1.0),
            LinearBackOffConfig(base_delay=1.0, step=0.5),
            RandomUniformBackOffConfig(base_delay=1.0, min_delay=0.5, max_delay=2.0),
            ExponentialBackOffConfig(base_delay=1.0, base=2.0),
        ]

        for config in configs:
            backoff = from_config(config)

            # Should implement BackOff protocol
            assert isinstance(backoff, BackOff)
            assert hasattr(backoff, "next_delay")
            assert callable(backoff.next_delay)

            # Should be able to calculate delays
            delay = backoff.next_delay(0)
            assert isinstance(delay, (int, float))
            assert delay >= 0

    def test_from_config_with_minimal_configurations(self):
        """Test factory with minimal configuration parameters."""
        minimal_configs = [
            FixedBackOffConfig(base_delay=1.0),
            LinearBackOffConfig(base_delay=1.0),
            RandomUniformBackOffConfig(base_delay=1.0, min_delay=0.5, max_delay=2.0),
            ExponentialBackOffConfig(base_delay=1.0),
        ]

        for config in minimal_configs:
            backoff = from_config(config)
            assert backoff is not None
            assert hasattr(backoff, "next_delay")

    def test_from_config_with_maximal_configurations(self):
        """Test factory with configurations using all available parameters."""
        maximal_configs = [
            FixedBackOffConfig(base_delay=2.0, jitter=(0.1, 0.5)),
            LinearBackOffConfig(base_delay=1.0, step=0.3, max=15.0, jitter=(-0.1, 0.2)),
            RandomUniformBackOffConfig(base_delay=0.8, min_delay=0.2, max_delay=4.0),
            ExponentialBackOffConfig(
                base_delay=0.5, base=1.5, max=30.0, jitter=(0.0, 0.3)
            ),
        ]

        for config in maximal_configs:
            backoff = from_config(config)
            assert backoff is not None
            assert hasattr(backoff, "next_delay")

    def test_from_config_creates_independent_instances(self):
        """Test that factory creates independent instances for the same config."""
        config = FixedBackOffConfig(base_delay=1.0)

        backoff1 = from_config(config)
        backoff2 = from_config(config)

        # Should be different instances
        assert backoff1 is not backoff2
        assert type(backoff1) is type(backoff2)
        assert backoff1._base_delay == backoff2._base_delay

    def test_from_config_preserves_config_immutability(self):
        """Test that creating backoffs doesn't modify the original config."""
        original_base_delay = 2.0
        original_jitter = (0.1, 0.3)

        config = FixedBackOffConfig(
            base_delay=original_base_delay, jitter=original_jitter
        )

        # Create backoff instance
        backoff = from_config(config)

        # Original config should be unchanged
        assert config.base_delay == original_base_delay
        assert config.jitter == original_jitter

        # Backoff should have the expected values
        assert backoff._base_delay == original_base_delay
        assert backoff._jitter == original_jitter

    def test_from_config_functional_integration(self):
        """Test that factory-created backoffs work correctly in practice."""
        # Create different backoff strategies
        configs_and_expected = [
            (FixedBackOffConfig(base_delay=2.0), [2.0, 2.0, 2.0]),
            (LinearBackOffConfig(base_delay=1.0, step=1.0), [1.0, 2.0, 3.0]),
            (ExponentialBackOffConfig(base_delay=1.0, base=2.0), [1.0, 2.0, 4.0]),
        ]

        for config, expected_delays in configs_and_expected:
            backoff = from_config(config)

            for attempt, expected_delay in enumerate(expected_delays):
                actual_delay = backoff.next_delay(attempt)
                assert actual_delay == expected_delay

    def test_from_config_with_edge_case_values(self):
        """Test factory with edge case configuration values."""
        edge_case_configs = [
            # Zero delays
            FixedBackOffConfig(base_delay=0.0),
            LinearBackOffConfig(base_delay=0.0, step=0.0),
            ExponentialBackOffConfig(base_delay=0.0, base=2.0),
            # Very small delays
            FixedBackOffConfig(base_delay=0.001),
            LinearBackOffConfig(base_delay=0.001, step=0.001),
            # Large delays
            FixedBackOffConfig(base_delay=300.0),
            ExponentialBackOffConfig(base_delay=10.0, base=2.0, max=600.0),
        ]

        for config in edge_case_configs:
            backoff = from_config(config)
            assert backoff is not None

            # Should be able to calculate delays without errors
            delay = backoff.next_delay(0)
            assert isinstance(delay, (int, float))
            assert delay >= 0

    def test_from_config_error_handling(self):
        """Test error handling for invalid configurations."""
        # Test with None
        with pytest.raises(ValueError):
            from_config(None)

        # Test with non-config objects
        invalid_configs = [
            "not a config",
            123,
            [],
            {},
            object(),
        ]

        for invalid_config in invalid_configs:
            with pytest.raises(ValueError):
                from_config(invalid_config)


class TestBackoffFactoryIntegration:
    """Integration tests for backoff factory."""

    def test_factory_with_real_retry_scenarios(self):
        """Test factory with realistic retry scenario configurations."""
        # Conservative retry for read operations
        conservative_config = ExponentialBackOffConfig(
            base_delay=0.1, base=1.5, max=10.0, jitter=(0.0, 0.1)
        )
        conservative_backoff = from_config(conservative_config)

        # Should start with small delays
        assert conservative_backoff.next_delay(0) == 0.1
        assert 0.15 <= conservative_backoff.next_delay(1) <= 0.25  # 0.15 + jitter

        # Aggressive retry for critical operations
        aggressive_config = ExponentialBackOffConfig(base_delay=1.0, base=2.0, max=60.0)
        aggressive_backoff = from_config(aggressive_config)

        # Should have more aggressive delays
        assert aggressive_backoff.next_delay(0) == 1.0
        assert aggressive_backoff.next_delay(1) == 2.0
        assert aggressive_backoff.next_delay(2) == 4.0

    def test_factory_maintains_backoff_behavior_consistency(self):
        """Test that factory-created backoffs maintain consistent behavior."""
        config = LinearBackOffConfig(base_delay=1.0, step=0.5, max=5.0)

        # Create multiple instances
        backoffs = [from_config(config) for _ in range(5)]

        # All should produce the same delays for the same attempts
        for attempt in range(10):
            delays = [backoff.next_delay(attempt) for backoff in backoffs]

            # All delays should be identical (no jitter in this config)
            assert all(delay == delays[0] for delay in delays)

            # Should respect the linear progression and max cap
            expected_delay = min(1.0 + 0.5 * attempt, 5.0)
            assert all(delay == expected_delay for delay in delays)

    def test_factory_supports_all_documented_config_types(self):
        """Test that factory supports all configuration types mentioned in docs."""
        # Test all config types that should be supported
        supported_configs = [
            ("Fixed", FixedBackOffConfig(base_delay=1.0)),
            ("Linear", LinearBackOffConfig(base_delay=1.0, step=0.5)),
            (
                "RandomUniform",
                RandomUniformBackOffConfig(
                    base_delay=1.0, min_delay=0.5, max_delay=2.0
                ),
            ),
            ("Exponential", ExponentialBackOffConfig(base_delay=1.0, base=2.0)),
        ]

        for config_name, config in supported_configs:
            try:
                backoff = from_config(config)
                assert backoff is not None, f"{config_name} config should be supported"
                assert hasattr(backoff, "next_delay"), (
                    f"{config_name} backoff should have next_delay method"
                )
            except Exception as e:
                pytest.fail(
                    f"Factory should support {config_name} config, but got: {e}"
                )
