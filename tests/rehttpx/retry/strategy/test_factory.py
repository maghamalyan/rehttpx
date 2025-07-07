"""Comprehensive tests for retry strategy factory module."""

import pytest

from rehttpx.retry.strategy.factory import from_config
from rehttpx.retry.config import RetryConfig
from rehttpx.retry.strategy.interface import RetryStrategy
from rehttpx.retry.strategy.default import DefaultRetryStrategy
from rehttpx.retry.backoff.config import (
    ExponentialBackOffConfig,
    FixedBackOffConfig,
    LinearBackOffConfig,
)


class TestRetryStrategyFactory:
    """Test retry strategy factory functionality."""

    def test_from_config_with_default_retry_config(self):
        """Test that default RetryConfig creates DefaultRetryStrategy instance."""
        config = RetryConfig()
        strategy = from_config(config)

        assert isinstance(strategy, DefaultRetryStrategy)
        assert strategy._config is config

    def test_from_config_with_custom_retry_config(self):
        """Test that custom RetryConfig creates DefaultRetryStrategy with custom settings."""
        backoff_config = ExponentialBackOffConfig(base_delay=2.0, base=3.0, max=120.0)
        config = RetryConfig(
            max_retries=5,
            retry_methods=["GET", "POST"],
            respect_retry_after_header=False,
            backoff=backoff_config,
        )
        strategy = from_config(config)

        assert isinstance(strategy, DefaultRetryStrategy)
        assert strategy._config is config
        assert strategy._config.max_retries == 5
        assert strategy._config.retry_methods == ["GET", "POST"]
        assert strategy._config.respect_retry_after_header is False
        assert strategy._config.backoff is backoff_config

    def test_from_config_returns_retry_strategy_protocol_compatible_object(self):
        """Test that created strategy implements RetryStrategy protocol."""
        config = RetryConfig(max_retries=3)
        strategy = from_config(config)

        # Should implement RetryStrategy protocol
        assert isinstance(strategy, RetryStrategy)
        assert hasattr(strategy, "should_retry")
        assert hasattr(strategy, "get_delay")
        assert callable(strategy.should_retry)
        assert callable(strategy.get_delay)

    def test_from_config_with_various_backoff_configurations(self):
        """Test factory with different backoff configurations."""
        backoff_configs = [
            ExponentialBackOffConfig(base_delay=1.0, base=2.0),
            FixedBackOffConfig(base_delay=2.0, jitter=(0.1, 0.3)),
            LinearBackOffConfig(base_delay=0.5, step=0.5, max=10.0),
        ]

        for backoff_config in backoff_configs:
            config = RetryConfig(max_retries=3, backoff=backoff_config)
            strategy = from_config(config)

            assert isinstance(strategy, DefaultRetryStrategy)
            assert isinstance(strategy, RetryStrategy)
            assert strategy._config.backoff is backoff_config

    def test_from_config_with_retry_method_configurations(self):
        """Test factory with different retry method configurations."""
        retry_method_configs = [
            "all",
            ["GET"],
            ["GET", "HEAD", "OPTIONS"],
            ["GET", "POST", "PUT", "DELETE"],
            [],
        ]

        for retry_methods in retry_method_configs:
            config = RetryConfig(max_retries=2, retry_methods=retry_methods)
            strategy = from_config(config)

            assert isinstance(strategy, DefaultRetryStrategy)
            assert strategy._config.retry_methods == retry_methods

    def test_from_config_with_custom_retry_on_function(self):
        """Test factory with custom retry_on function."""

        def custom_retry_on(exception):
            return isinstance(exception, (ConnectionError, TimeoutError))

        config = RetryConfig(max_retries=4, retry_on=custom_retry_on)
        strategy = from_config(config)

        assert isinstance(strategy, DefaultRetryStrategy)
        assert strategy._config.retry_on is custom_retry_on

    def test_from_config_creates_independent_instances(self):
        """Test that factory creates independent strategy instances."""
        config = RetryConfig(max_retries=3)

        strategy1 = from_config(config)
        strategy2 = from_config(config)

        # Should be different instances
        assert strategy1 is not strategy2
        assert type(strategy1) is type(strategy2)

        # But should use the same config
        assert strategy1._config is strategy2._config is config

    def test_from_config_preserves_config_immutability(self):
        """Test that creating strategies doesn't modify the original config."""
        original_max_retries = 5
        original_methods = ["GET", "POST"]

        config = RetryConfig(
            max_retries=original_max_retries, retry_methods=original_methods
        )

        # Create strategy instance
        strategy = from_config(config)

        # Original config should be unchanged
        assert config.max_retries == original_max_retries
        assert config.retry_methods == original_methods

        # Strategy should reference the same config
        assert strategy._config is config
        assert strategy._config.max_retries == original_max_retries
        assert strategy._config.retry_methods == original_methods

    def test_from_config_functional_integration(self):
        """Test that factory-created strategies work correctly in practice."""
        config = RetryConfig(
            max_retries=3,
            retry_methods=["GET"],
            backoff=ExponentialBackOffConfig(base_delay=1.0, base=2.0),
        )
        strategy = from_config(config)

        # Should be able to make retry decisions
        result = strategy.should_retry(1)
        assert hasattr(result, "should_retry")
        assert hasattr(result, "max_attempts_reached")

        # Should be able to calculate delays
        delay = strategy.get_delay(1)
        assert isinstance(delay, (int, float))
        assert delay >= 0

    def test_from_config_with_zero_max_retries(self):
        """Test factory with zero max retries (disabled retries)."""
        config = RetryConfig(max_retries=0)
        strategy = from_config(config)

        assert isinstance(strategy, DefaultRetryStrategy)
        assert strategy._config.max_retries == 0

        # Should indicate no retries
        result = strategy.should_retry(1)
        assert not result.should_retry
        assert result.max_attempts_reached

    def test_from_config_with_high_max_retries(self):
        """Test factory with very high max retries."""
        config = RetryConfig(max_retries=100)
        strategy = from_config(config)

        assert isinstance(strategy, DefaultRetryStrategy)
        assert strategy._config.max_retries == 100

        # Should allow many retries
        for attempt in range(1, 50):
            result = strategy.should_retry(attempt)
            assert result.should_retry
            assert not result.max_attempts_reached


class TestRetryStrategyFactoryEdgeCases:
    """Test edge cases and boundary conditions for strategy factory."""

    def test_from_config_with_none_config_raises_error(self):
        """Test that None config raises appropriate error."""
        with pytest.raises((TypeError, AttributeError)):
            from_config(None)

    def test_from_config_with_invalid_config_type_raises_error(self):
        """Test that invalid config types raise appropriate errors."""
        invalid_configs = [
            "not a config",
            123,
            [],
            {},
            object(),
        ]

        for invalid_config in invalid_configs:
            with pytest.raises((TypeError, AttributeError)):
                from_config(invalid_config)

    def test_from_config_with_minimal_retry_config(self):
        """Test factory with minimal RetryConfig settings."""
        # Use only required parameters
        config = RetryConfig()  # All defaults
        strategy = from_config(config)

        assert isinstance(strategy, DefaultRetryStrategy)
        assert strategy._config.max_retries == 3  # Default
        assert strategy._config.retry_methods == "all"  # Default
        assert strategy._config.respect_retry_after_header is True  # Default

    def test_from_config_with_complex_retry_config(self):
        """Test factory with complex RetryConfig with all options."""

        def complex_retry_on(exception):
            return isinstance(exception, ConnectionError) or (
                isinstance(exception, Exception) and "timeout" in str(exception).lower()
            )

        backoff_config = ExponentialBackOffConfig(
            base_delay=0.5, base=1.8, max=45.0, jitter=(0.1, 0.4)
        )

        config = RetryConfig(
            max_retries=7,
            retry_on=complex_retry_on,
            respect_retry_after_header=False,
            retry_methods=["GET", "HEAD", "OPTIONS", "POST"],
            backoff=backoff_config,
        )

        strategy = from_config(config)

        assert isinstance(strategy, DefaultRetryStrategy)
        assert strategy._config.max_retries == 7
        assert strategy._config.retry_on is complex_retry_on
        assert strategy._config.respect_retry_after_header is False
        assert strategy._config.retry_methods == ["GET", "HEAD", "OPTIONS", "POST"]
        assert strategy._config.backoff is backoff_config


class TestRetryStrategyFactoryIntegration:
    """Integration tests for retry strategy factory."""

    def test_factory_creates_strategies_that_work_with_real_scenarios(self):
        """Test that factory-created strategies work in realistic retry scenarios."""
        # Conservative retry for read-only operations
        conservative_config = RetryConfig(
            max_retries=3,
            retry_methods=["GET", "HEAD", "OPTIONS"],
            backoff=ExponentialBackOffConfig(
                base_delay=0.3, base=1.5, jitter=(0.0, 0.1)
            ),
        )
        conservative_strategy = from_config(conservative_config)

        # Should allow limited retries
        assert conservative_strategy.should_retry(1).should_retry
        assert conservative_strategy.should_retry(2).should_retry
        assert not conservative_strategy.should_retry(3).should_retry

        # Should have conservative delays
        delay1 = conservative_strategy.get_delay(0)
        delay2 = conservative_strategy.get_delay(1)
        assert 0.3 <= delay1 <= 0.5  # Base + small jitter
        assert 0.45 <= delay2 <= 0.65  # Exponential + jitter

        # Aggressive retry for critical operations
        aggressive_config = RetryConfig(
            max_retries=5,
            retry_methods=["GET", "POST", "PUT"],
            backoff=ExponentialBackOffConfig(base_delay=1.0, base=2.0, max=60.0),
        )
        aggressive_strategy = from_config(aggressive_config)

        # Should allow more retries
        for attempt in range(0, 5):
            assert aggressive_strategy.should_retry(attempt).should_retry
        assert not aggressive_strategy.should_retry(5).should_retry

        # Should have more aggressive delays
        delay1 = aggressive_strategy.get_delay(1)
        delay2 = aggressive_strategy.get_delay(2)
        assert delay1 == 2.0  # 1.0 * 2^1
        assert delay2 == 4.0  # 1.0 * 2^2

    def test_factory_maintains_strategy_behavior_consistency(self):
        """Test that factory-created strategies maintain consistent behavior."""
        config = RetryConfig(max_retries=3, backoff=FixedBackOffConfig(base_delay=2.0))

        # Create multiple strategy instances
        strategies = [from_config(config) for _ in range(5)]

        # All should make the same decisions
        for attempt in range(1, 6):
            results = [strategy.should_retry(attempt) for strategy in strategies]
            delays = [strategy.get_delay(attempt) for strategy in strategies]

            # All should make the same retry decision
            assert all(
                result.should_retry == results[0].should_retry for result in results
            )
            assert all(
                result.max_attempts_reached == results[0].max_attempts_reached
                for result in results
            )

            # All should calculate the same delays (fixed backoff, no jitter)
            assert all(delay == delays[0] for delay in delays)

    def test_factory_creates_strategies_compatible_with_protocol_usage(self):
        """Test that factory creates strategies that work with protocol-based code."""

        def retry_with_strategy(strategy: RetryStrategy, max_attempts: int):
            """Function that uses RetryStrategy protocol."""
            attempts = []
            for attempt in range(1, max_attempts + 1):
                result = strategy.should_retry(attempt)
                if result.should_retry:
                    delay = strategy.get_delay(attempt)
                    attempts.append((attempt, delay))
                else:
                    break
            return attempts

        # Test with different configurations
        configs = [
            RetryConfig(max_retries=2, backoff=FixedBackOffConfig(base_delay=1.0)),
            RetryConfig(
                max_retries=3,
                backoff=ExponentialBackOffConfig(base_delay=0.5, base=2.0),
            ),
        ]

        for config in configs:
            strategy = from_config(config)
            attempts = retry_with_strategy(strategy, 10)

            # Should have made the expected number of attempts
            assert len(attempts) <= config.max_retries

            # Each attempt should have valid delay
            for attempt_num, delay in attempts:
                assert isinstance(attempt_num, int)
                assert isinstance(delay, (int, float))
                assert delay >= 0

    def test_factory_supports_strategy_composition_patterns(self):
        """Test that factory-created strategies can be used in composition patterns."""

        # Create a composite that uses multiple strategies for different scenarios
        class ScenarioBasedStrategy:
            def __init__(
                self, read_strategy: RetryStrategy, write_strategy: RetryStrategy
            ):
                self.read_strategy = read_strategy
                self.write_strategy = write_strategy

            def get_strategy_for_method(self, method: str) -> RetryStrategy:
                if method.upper() in ["GET", "HEAD", "OPTIONS"]:
                    return self.read_strategy
                else:
                    return self.write_strategy

        # Create different strategies for read vs write operations
        read_config = RetryConfig(
            max_retries=4, retry_methods=["GET", "HEAD", "OPTIONS"]
        )
        write_config = RetryConfig(
            max_retries=1, retry_methods=["POST", "PUT", "DELETE"]
        )

        read_strategy = from_config(read_config)
        write_strategy = from_config(write_config)

        composite = ScenarioBasedStrategy(read_strategy, write_strategy)

        # Should route to appropriate strategies
        get_strategy = composite.get_strategy_for_method("GET")
        post_strategy = composite.get_strategy_for_method("POST")

        assert get_strategy is read_strategy
        assert post_strategy is write_strategy

        # Strategies should behave differently
        assert get_strategy.should_retry(3).should_retry
        assert not (post_strategy.should_retry(2).should_retry)
