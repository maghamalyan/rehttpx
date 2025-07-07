"""Comprehensive tests for the retry configuration module."""

import pytest

from rehttpx.retry.config import RetryConfig
from rehttpx.retry.backoff.config import (
    ExponentialBackOffConfig,
    FixedBackOffConfig,
    LinearBackOffConfig,
    RandomUniformBackOffConfig,
)
from rehttpx.retry.backoff.backoff import (
    ExponentialBackOff,
    FixedBackOff,
    LinearBackOff,
    RandomUniformBackOff,
)


class TestRetryConfigInitialization:
    """Test RetryConfig initialization and default values."""

    def test_default_initialization(self):
        """Test that RetryConfig initializes with proper defaults."""
        config = RetryConfig()

        # Check default values
        assert config.max_retries == 3
        assert config.retry_on is None
        assert config.respect_retry_after_header is True
        assert config.retry_methods == "all"

        # Check that backoff config is created properly
        assert isinstance(config.backoff, ExponentialBackOffConfig)
        assert config.backoff.base_delay == 0.0
        assert config.backoff.base == 2.0

    def test_custom_initialization_with_backoff_config(self):
        """Test initialization with custom backoff configuration."""
        backoff_config = FixedBackOffConfig(base_delay=1.0, jitter=(0.1, 0.5))
        config = RetryConfig(
            max_retries=5,
            retry_on=lambda e: True,
            respect_retry_after_header=False,
            retry_methods=["GET", "POST"],
            backoff=backoff_config,
        )

        assert config.max_retries == 5
        assert config.retry_on is not None
        assert config.respect_retry_after_header is False
        assert config.retry_methods == ["GET", "POST"]
        assert config.backoff is backoff_config
        assert config.backoff.base_delay == 1.0
        assert config.backoff.jitter == (0.1, 0.5)

    def test_custom_initialization_with_backoff_instance(self):
        """Test initialization with actual BackOff instance."""
        backoff_config = LinearBackOffConfig(base_delay=0.5, step=0.2, max=10.0)
        backoff_instance = LinearBackOff(backoff_config)

        config = RetryConfig(
            max_retries=2,
            backoff=backoff_instance,
            retry_methods=["GET", "HEAD", "OPTIONS"],
        )

        assert config.backoff is backoff_instance
        assert config.max_retries == 2
        assert config.retry_methods == ["GET", "HEAD", "OPTIONS"]

    def test_retry_methods_all_literal(self):
        """Test initialization with 'all' literal for retry methods."""
        config = RetryConfig(retry_methods="all")
        assert config.retry_methods == "all"


class TestRetryConfigMethods:
    """Test RetryConfig methods."""

    def test_get_backoff_with_config(self):
        """Test that get_backoff returns a BackOff instance when backoff is a config."""
        backoff_config = ExponentialBackOffConfig(base_delay=1.0, base=2.5, max=60.0)
        config = RetryConfig(backoff=backoff_config)

        backoff = config.get_backoff()

        assert isinstance(backoff, ExponentialBackOff)
        assert backoff._base_delay == 1.0
        assert backoff._base == 2.5
        assert backoff._max == 60.0

    def test_get_backoff_with_existing_instance(self):
        """Test that get_backoff returns the existing instance when backoff is already an instance."""
        backoff_config = FixedBackOffConfig(base_delay=2.0)
        existing_backoff = FixedBackOff(backoff_config)
        config = RetryConfig(backoff=existing_backoff)

        backoff = config.get_backoff()

        assert backoff is existing_backoff

    def test_get_backoff_with_default_config(self):
        """Test get_backoff with default configuration."""
        config = RetryConfig()

        backoff = config.get_backoff()

        assert isinstance(backoff, ExponentialBackOff)
        assert backoff._base_delay == 0.0
        assert backoff._base == 2.0
        assert backoff._max is None

    def test_multiple_get_backoff_calls_return_different_instances(self):
        """Test that multiple calls to get_backoff return different instances when using config."""
        config = RetryConfig()

        backoff1 = config.get_backoff()
        backoff2 = config.get_backoff()

        # Should be different instances
        assert backoff1 is not backoff2
        assert type(backoff1) is type(backoff2)
        # But should have the same configuration values
        assert backoff1._base_delay == backoff2._base_delay
        assert backoff1._base == backoff2._base

    def test_multiple_get_backoff_calls_return_same_instance_for_backoff_objects(self):
        """Test that multiple calls return the same instance when backoff is already an instance."""
        backoff_config = LinearBackOffConfig(base_delay=1.0, step=0.5)
        existing_backoff = LinearBackOff(backoff_config)
        config = RetryConfig(backoff=existing_backoff)

        backoff1 = config.get_backoff()
        backoff2 = config.get_backoff()

        # Should be the same instance
        assert backoff1 is backoff2
        assert backoff1 is existing_backoff


class TestRetryConfigValidation:
    """Test validation and error handling in RetryConfig."""

    def test_negative_max_retries_raises_error(self):
        """Test that negative max_retries raises ValueError."""
        with pytest.raises(ValueError, match="max_retries must be non-negative"):
            RetryConfig(max_retries=-1)

    def test_zero_max_retries_is_valid(self):
        """Test that zero max_retries is valid (disables retries)."""
        config = RetryConfig(max_retries=0)
        assert config.max_retries == 0

    def test_retry_methods_are_converted_to_uppercase(self):
        """Test that retry methods are converted to uppercase."""
        config = RetryConfig(retry_methods=["get", "post", "Put", "DELETE"])
        assert config.retry_methods == ["GET", "POST", "PUT", "DELETE"]


class TestRetryConfigUsagePatterns:
    """Test common usage patterns for RetryConfig."""

    def test_basic_retry_configuration(self):
        """Test basic retry configuration."""
        config = RetryConfig(max_retries=3, retry_methods=["GET", "HEAD", "OPTIONS"])

        assert config.max_retries == 3
        assert config.retry_methods == ["GET", "HEAD", "OPTIONS"]
        assert config.respect_retry_after_header is True

        backoff = config.get_backoff()
        assert isinstance(backoff, ExponentialBackOff)

    def test_aggressive_retry_for_critical_apis(self):
        """Test aggressive retry configuration for critical APIs."""
        exponential_config = ExponentialBackOffConfig(
            base_delay=1.0, base=2.0, max=120.0, jitter=(0.0, 0.5)
        )
        config = RetryConfig(
            max_retries=5,
            retry_methods=["GET", "POST", "PUT"],
            respect_retry_after_header=True,
            backoff=exponential_config,
        )

        assert config.max_retries == 5
        assert config.retry_methods == ["GET", "POST", "PUT"]
        assert config.respect_retry_after_header is True

        backoff = config.get_backoff()
        assert isinstance(backoff, ExponentialBackOff)
        assert backoff._base_delay == 1.0
        assert backoff._max == 120.0

    def test_conservative_retry_for_read_only_operations(self):
        """Test conservative retry configuration for read-only operations."""
        exponential_config = ExponentialBackOffConfig(
            base_delay=0.3, base=2.0, jitter=(0.0, 0.1)
        )
        config = RetryConfig(
            max_retries=2,
            retry_methods=["GET", "HEAD", "OPTIONS"],
            backoff=exponential_config,
        )

        assert config.max_retries == 2
        assert config.retry_methods == ["GET", "HEAD", "OPTIONS"]

        backoff = config.get_backoff()
        assert backoff._base_delay == 0.3
        assert backoff._jitter == (0.0, 0.1)

    def test_disable_retries_completely(self):
        """Test configuration that disables retries completely."""
        config = RetryConfig(max_retries=0)

        assert config.max_retries == 0

    def test_custom_retry_condition(self):
        """Test configuration with custom retry condition."""

        def custom_retry_on(exception):
            return isinstance(exception, ConnectionError)

        config = RetryConfig(max_retries=3, retry_on=custom_retry_on)

        assert config.retry_on is custom_retry_on
        # Test the function works
        assert config.retry_on(ConnectionError()) is True
        assert config.retry_on(ValueError()) is False

    def test_fixed_backoff_strategy(self):
        """Test configuration with fixed backoff strategy."""
        fixed_config = FixedBackOffConfig(base_delay=2.0, jitter=(0.1, 0.3))
        config = RetryConfig(max_retries=4, backoff=fixed_config)

        backoff = config.get_backoff()
        assert isinstance(backoff, FixedBackOff)
        assert backoff._base_delay == 2.0
        assert backoff._jitter == (0.1, 0.3)

    def test_linear_backoff_strategy(self):
        """Test configuration with linear backoff strategy."""
        linear_config = LinearBackOffConfig(
            base_delay=0.5, step=0.5, max=10.0, jitter=(-0.1, 0.1)
        )
        config = RetryConfig(max_retries=5, backoff=linear_config)

        backoff = config.get_backoff()
        assert isinstance(backoff, LinearBackOff)
        assert backoff._base_delay == 0.5
        assert backoff._step == 0.5
        assert backoff._max == 10.0

    def test_random_uniform_backoff_strategy(self):
        """Test configuration with random uniform backoff strategy."""
        random_config = RandomUniformBackOffConfig(
            base_delay=0.1, min_delay=0.5, max_delay=3.0
        )
        config = RetryConfig(max_retries=3, backoff=random_config)

        backoff = config.get_backoff()
        assert isinstance(backoff, RandomUniformBackOff)
        assert backoff._base_delay == 0.1
        assert backoff._min_delay == 0.5
        assert backoff._max_delay == 3.0


class TestRetryConfigIntegration:
    """Integration tests for RetryConfig with actual backoff functionality."""

    def test_config_integration_with_exponential_backoff(self):
        """Test that config integrates properly with exponential backoff."""
        exponential_config = ExponentialBackOffConfig(
            base_delay=1.0, base=2.0, max=16.0
        )
        config = RetryConfig(max_retries=4, backoff=exponential_config)

        backoff = config.get_backoff()

        # Verify backoff is configured correctly
        assert backoff._base_delay == 1.0
        assert backoff._base == 2.0
        assert backoff._max == 16.0

        # Verify the backoff can be used (basic functionality test)
        assert hasattr(backoff, "next_delay")
        assert callable(backoff.next_delay)

        # Test actual delay calculation
        assert backoff.next_delay(0) == 1.0  # 1.0 * 2^0
        assert backoff.next_delay(1) == 2.0  # 1.0 * 2^1
        assert backoff.next_delay(2) == 4.0  # 1.0 * 2^2
        assert backoff.next_delay(3) == 8.0  # 1.0 * 2^3
        assert backoff.next_delay(4) == 16.0  # 1.0 * 2^4 capped at max
        assert backoff.next_delay(5) == 16.0  # Still capped at max

    def test_different_configs_create_different_backoffs(self):
        """Test that different configs result in different backoff behavior."""
        config1 = RetryConfig(
            backoff=ExponentialBackOffConfig(base_delay=1.0, base=2.0)
        )
        config2 = RetryConfig(backoff=FixedBackOffConfig(base_delay=1.0))

        backoff1 = config1.get_backoff()
        backoff2 = config2.get_backoff()

        assert type(backoff1) is not type(backoff2)
        assert backoff1.next_delay(0) == backoff2.next_delay(
            0
        )  # Both 1.0 for first attempt
        assert backoff1.next_delay(1) != backoff2.next_delay(1)  # 2.0 vs 1.0
        assert backoff1.next_delay(2) != backoff2.next_delay(2)  # 4.0 vs 1.0

    def test_config_immutability(self):
        """Test that getting backoffs doesn't modify the original config."""
        original_max_retries = 3
        original_base_delay = 1.0

        exponential_config = ExponentialBackOffConfig(base_delay=original_base_delay)
        config = RetryConfig(
            max_retries=original_max_retries, backoff=exponential_config
        )

        # Get backoff (which might modify internal state)
        config.get_backoff()

        # Original config should be unchanged
        assert config.max_retries == original_max_retries
        assert config.backoff.base_delay == original_base_delay


class TestRetryConfigDocumentationExamples:
    """Test the examples from the RetryConfig docstring."""

    def test_basic_retry_configuration_example(self):
        """Test the basic example from the docstring."""
        # Note: The docstring example uses parameters that don't exist in the actual class
        # We'll test the equivalent using the actual API
        exponential_config = ExponentialBackOffConfig(base_delay=0.5, max=30.0)
        config = RetryConfig(max_retries=3, backoff=exponential_config)

        assert config.max_retries == 3

        backoff = config.get_backoff()
        assert backoff._base_delay == 0.5
        assert backoff._max == 30.0

    def test_aggressive_retry_example(self):
        """Test the aggressive retry example from the docstring."""
        exponential_config = ExponentialBackOffConfig(base_delay=1.0, max=120.0)
        config = RetryConfig(
            max_retries=5,
            retry_methods=["GET", "POST", "PUT"],
            respect_retry_after_header=True,
            backoff=exponential_config,
        )

        assert config.max_retries == 5
        assert config.retry_methods == ["GET", "POST", "PUT"]
        assert config.respect_retry_after_header is True

        backoff = config.get_backoff()
        assert backoff._base_delay == 1.0
        assert backoff._max == 120.0

    def test_conservative_retry_example(self):
        """Test the conservative retry example from the docstring."""
        exponential_config = ExponentialBackOffConfig(
            base_delay=0.3,
            jitter=(0.0, 0.1),  # Add randomization
        )
        config = RetryConfig(
            max_retries=2,
            retry_methods=["GET", "HEAD", "OPTIONS"],
            backoff=exponential_config,
        )

        assert config.max_retries == 2
        assert config.retry_methods == ["GET", "HEAD", "OPTIONS"]

        backoff = config.get_backoff()
        assert backoff._base_delay == 0.3
        assert backoff._jitter == (0.0, 0.1)

    def test_disable_retries_example(self):
        """Test the disable retries example from the docstring."""
        config = RetryConfig(max_retries=0)

        assert config.max_retries == 0


class TestRetryConfigEdgeCases:
    """Test edge cases and boundary conditions."""

    def test_very_high_max_retries(self):
        """Test configuration with very high max retries."""
        config = RetryConfig(max_retries=100)

        assert config.max_retries == 100

    def test_empty_retry_methods_list(self):
        """Test configuration with empty retry methods list."""
        config = RetryConfig(retry_methods=[])

        assert config.retry_methods == []

    def test_single_retry_method(self):
        """Test configuration with single retry method."""
        config = RetryConfig(retry_methods=["GET"])

        assert config.retry_methods == ["GET"]

    def test_mixed_case_retry_methods(self):
        """Test that mixed case retry methods are normalized."""
        config = RetryConfig(retry_methods=["get", "POST", "Put", "dElEtE"])

        assert config.retry_methods == ["GET", "POST", "PUT", "DELETE"]

    def test_dataclass_fields(self):
        """Test that RetryConfig is properly structured as a dataclass."""
        config = RetryConfig()

        # Should have the expected fields
        assert hasattr(config, "max_retries")
        assert hasattr(config, "retry_on")
        assert hasattr(config, "respect_retry_after_header")
        assert hasattr(config, "retry_methods")
        assert hasattr(config, "backoff")

        # Should support dataclass operations
        config2 = RetryConfig(max_retries=config.max_retries)
        assert config2.max_retries == config.max_retries

    def test_none_retry_on_function(self):
        """Test that None retry_on function is handled correctly."""
        config = RetryConfig(retry_on=None)

        assert config.retry_on is None

    def test_callable_retry_on_function(self):
        """Test that callable retry_on functions work correctly."""

        def always_retry(exception):
            return True

        def never_retry(exception):
            return False

        config1 = RetryConfig(retry_on=always_retry)
        config2 = RetryConfig(retry_on=never_retry)

        assert config1.retry_on is always_retry
        assert config2.retry_on is never_retry

        # Test the functions work
        test_exception = Exception("test")
        assert config1.retry_on(test_exception) is True
        assert config2.retry_on(test_exception) is False
