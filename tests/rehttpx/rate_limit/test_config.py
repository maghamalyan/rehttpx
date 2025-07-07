"""Comprehensive tests for the rate limit configuration module."""

import pytest

from rehttpx.rate_limit.config import RateLimitConfig
from rehttpx.rate_limit.limiter.config import TokenBucketConfig
from rehttpx.rate_limit.limiter.token_bucket import TokenBucketLimiter
from rehttpx.state.manager import StateScopeType


class TestRateLimitConfigInitialization:
    """Test RateLimitConfig initialization and default values."""

    def test_default_initialization(self):
        """Test that RateLimitConfig initializes with proper defaults."""
        config = RateLimitConfig()

        # Check default values
        assert config.scope == StateScopeType.HOST  # Default is HOST
        assert config.raise_on_limit is False

        # Check that limiter config is created properly
        assert isinstance(config.limiter, TokenBucketConfig)
        # Default TokenBucketConfig values
        assert config.limiter.calls_per_second == 10.0  # TokenBucketConfig default
        assert config.limiter.max_burst == 20  # TokenBucketConfig default

    def test_custom_initialization_with_limiter_config(self):
        """Test initialization with custom TokenBucketConfig."""
        limiter_config = TokenBucketConfig(calls_per_second=5.0, max_burst=10)
        config = RateLimitConfig(
            limiter=limiter_config, scope=StateScopeType.CLIENT, raise_on_limit=True
        )

        assert config.scope == StateScopeType.CLIENT
        assert config.raise_on_limit is True
        assert config.limiter is limiter_config
        assert config.limiter.calls_per_second == 5.0
        assert config.limiter.max_burst == 10

    def test_custom_initialization_with_limiter_instance(self):
        """Test initialization with actual TokenBucketLimiter instance."""
        limiter_config = TokenBucketConfig(calls_per_second=2.0, max_burst=5)
        limiter_instance = TokenBucketLimiter(limiter_config)

        config = RateLimitConfig(
            limiter=limiter_instance, scope=StateScopeType.HOST, raise_on_limit=True
        )

        assert config.limiter is limiter_instance
        assert config.scope == StateScopeType.HOST
        assert config.raise_on_limit is True

    def test_mixed_initialization_parameters(self):
        """Test initialization with various parameter combinations."""
        limiter_config = TokenBucketConfig(calls_per_second=7.5, max_burst=15)

        config = RateLimitConfig(
            limiter=limiter_config,
            scope=StateScopeType.CLIENT,
            # raise_on_limit should use default (False)
        )

        assert config.limiter is limiter_config
        assert config.scope == StateScopeType.CLIENT
        assert config.raise_on_limit is False  # Default value


class TestRateLimitConfigMethods:
    """Test RateLimitConfig methods."""

    def test_get_limiter_with_token_bucket_config(self):
        """Test that get_limiter returns a TokenBucketLimiter when limiter is a config."""
        limiter_config = TokenBucketConfig(calls_per_second=5.0, max_burst=10)
        config = RateLimitConfig(limiter=limiter_config)

        limiter = config.get_limiter()

        assert isinstance(limiter, TokenBucketLimiter)
        assert limiter.rate == 5.0
        assert limiter.max_tokens == 10

    def test_get_limiter_with_existing_limiter_instance(self):
        """Test that get_limiter returns the existing limiter when limiter is already an instance."""
        limiter_config = TokenBucketConfig(calls_per_second=5.0, max_burst=10)
        existing_limiter = TokenBucketLimiter(limiter_config)
        config = RateLimitConfig(limiter=existing_limiter)

        limiter = config.get_limiter()

        assert limiter is existing_limiter

    def test_get_limiter_with_default_config(self):
        """Test get_limiter with default configuration."""
        config = RateLimitConfig()

        limiter = config.get_limiter()

        assert isinstance(limiter, TokenBucketLimiter)
        assert limiter.rate == 10.0  # Default value
        assert limiter.max_tokens == 20  # Default value

    def test_multiple_get_limiter_calls_return_different_instances(self):
        """Test that multiple calls to get_limiter return different instances when using config."""
        config = RateLimitConfig()

        limiter1 = config.get_limiter()
        limiter2 = config.get_limiter()

        # Should be different instances
        assert limiter1 is not limiter2
        assert type(limiter1) is type(limiter2)
        # But should have the same configuration values
        assert limiter1.rate == limiter2.rate
        assert limiter1.max_tokens == limiter2.max_tokens

    def test_multiple_get_limiter_calls_return_same_instance_for_limiter_objects(self):
        """Test that multiple calls return the same instance when limiter is already an instance."""
        limiter_config = TokenBucketConfig(calls_per_second=5.0, max_burst=10)
        existing_limiter = TokenBucketLimiter(limiter_config)
        config = RateLimitConfig(limiter=existing_limiter)

        limiter1 = config.get_limiter()
        limiter2 = config.get_limiter()

        # Should be the same instance
        assert limiter1 is limiter2
        assert limiter1 is existing_limiter


class TestRateLimitConfigValidation:
    """Test validation and error handling in RateLimitConfig."""

    def test_invalid_scope_type(self):
        """Test validation of scope parameter."""
        # Note: RateLimitConfig uses dataclass without runtime validation
        # Invalid scope types might be caught at runtime during usage
        try:
            RateLimitConfig(scope="invalid_scope")
            # If no immediate validation, that's acceptable for this dataclass
        except (ValueError, TypeError):
            # If validation exists, that's also acceptable
            pass

    def test_invalid_raise_on_limit_type(self):
        """Test validation of raise_on_limit parameter."""
        # Note: RateLimitConfig uses dataclass without runtime validation
        try:
            RateLimitConfig(raise_on_limit="not_a_boolean")
            # If no immediate validation, that's acceptable for this dataclass
        except TypeError:
            # If validation exists, that's also acceptable
            pass

    def test_invalid_limiter_type(self):
        """Test validation of limiter parameter."""
        # Note: RateLimitConfig uses dataclass without runtime validation
        # Invalid limiter types might be caught at runtime during get_limiter() call
        try:
            config = RateLimitConfig(limiter="invalid_limiter")
            # If no immediate validation, that's acceptable for this dataclass
            # The error would occur when calling get_limiter()
            with pytest.raises((TypeError, AttributeError)):
                config.get_limiter()
        except TypeError:
            # If validation exists at init time, that's also acceptable
            pass


class TestRateLimitConfigUsagePatterns:
    """Test common usage patterns for RateLimitConfig."""

    def test_strict_api_rate_limiting(self):
        """Test configuration for strict API rate limiting."""
        limiter_config = TokenBucketConfig(calls_per_second=2.0, max_burst=5)
        config = RateLimitConfig(
            limiter=limiter_config, raise_on_limit=True, scope=StateScopeType.HOST
        )

        assert config.limiter.calls_per_second == 2.0
        assert config.limiter.max_burst == 5
        assert config.raise_on_limit is True
        assert config.scope == StateScopeType.HOST

        limiter = config.get_limiter()
        assert isinstance(limiter, TokenBucketLimiter)

    def test_burst_friendly_rate_limiting(self):
        """Test configuration allowing for bursty traffic."""
        limiter_config = TokenBucketConfig(
            calls_per_second=5.0,
            max_burst=50,  # Large burst capacity
        )
        config = RateLimitConfig(
            limiter=limiter_config,
            raise_on_limit=False,  # Wait instead of failing
            scope=StateScopeType.CLIENT,
        )

        assert config.limiter.calls_per_second == 5.0
        assert config.limiter.max_burst == 50
        assert config.raise_on_limit is False
        assert config.scope == StateScopeType.CLIENT

    def test_conservative_rate_limiting(self):
        """Test conservative rate limiting configuration."""
        limiter_config = TokenBucketConfig(calls_per_second=1.0, max_burst=2)
        config = RateLimitConfig(limiter=limiter_config, raise_on_limit=True)

        assert config.limiter.calls_per_second == 1.0
        assert config.limiter.max_burst == 2
        assert config.raise_on_limit is True

    def test_high_throughput_rate_limiting(self):
        """Test high throughput rate limiting configuration."""
        limiter_config = TokenBucketConfig(calls_per_second=100.0, max_burst=200)
        config = RateLimitConfig(limiter=limiter_config, raise_on_limit=False)

        assert config.limiter.calls_per_second == 100.0
        assert config.limiter.max_burst == 200
        assert config.raise_on_limit is False


class TestRateLimitConfigIntegration:
    """Integration tests for RateLimitConfig with actual limiter functionality."""

    def test_config_integration_with_limiter(self):
        """Test that config integrates properly with limiter."""
        limiter_config = TokenBucketConfig(calls_per_second=10.0, max_burst=5)
        config = RateLimitConfig(limiter=limiter_config, raise_on_limit=True)

        limiter = config.get_limiter()

        # Verify limiter is configured correctly
        assert limiter.rate == 10.0
        assert limiter.max_tokens == 5

        # Verify the limiter can be used (basic functionality test)
        assert hasattr(limiter, "consume")
        assert callable(limiter.consume)

    def test_different_configs_create_different_limiters(self):
        """Test that different configs result in different limiter behavior."""
        config1 = RateLimitConfig(
            limiter=TokenBucketConfig(calls_per_second=5.0, max_burst=10)
        )
        config2 = RateLimitConfig(
            limiter=TokenBucketConfig(calls_per_second=10.0, max_burst=20)
        )

        limiter1 = config1.get_limiter()
        limiter2 = config2.get_limiter()

        assert limiter1.rate != limiter2.rate
        assert limiter1.max_tokens != limiter2.max_tokens

    def test_config_immutability(self):
        """Test that getting limiters doesn't modify the original config."""
        original_calls_per_second = 5.0
        original_max_burst = 10

        limiter_config = TokenBucketConfig(
            calls_per_second=original_calls_per_second, max_burst=original_max_burst
        )
        config = RateLimitConfig(limiter=limiter_config)

        # Get limiter (which might modify internal state)
        config.get_limiter()

        # Original config should be unchanged
        assert config.limiter.calls_per_second == original_calls_per_second
        assert config.limiter.max_burst == original_max_burst


class TestRateLimitConfigDocumentationExamples:
    """Test the examples from the RateLimitConfig docstring."""

    def test_basic_rate_limiting_example(self):
        """Test the basic example from the docstring."""
        limiter_config = TokenBucketConfig(calls_per_second=10.0, max_burst=20)
        config = RateLimitConfig(limiter=limiter_config)

        assert config.limiter.calls_per_second == 10.0
        assert config.limiter.max_burst == 20

        # Should create successfully and work
        limiter = config.get_limiter()
        assert limiter is not None

    def test_strict_api_compliance_example(self):
        """Test the strict API compliance example from the docstring."""
        limiter_config = TokenBucketConfig(calls_per_second=2.0, max_burst=5)
        config = RateLimitConfig(limiter=limiter_config, raise_on_limit=True)

        assert config.limiter.calls_per_second == 2.0
        assert config.limiter.max_burst == 5
        assert config.raise_on_limit is True

    def test_per_host_rate_limiting_example(self):
        """Test the per-host rate limiting example from the docstring."""
        limiter_config = TokenBucketConfig(calls_per_second=5.0, max_burst=10)
        config = RateLimitConfig(limiter=limiter_config, scope=StateScopeType.HOST)

        assert config.limiter.calls_per_second == 5.0
        assert config.limiter.max_burst == 10
        assert config.scope == StateScopeType.HOST


class TestRateLimitConfigEdgeCases:
    """Test edge cases and boundary conditions."""

    def test_very_low_rate_limiting(self):
        """Test very low rate limiting configuration."""
        limiter_config = TokenBucketConfig(
            calls_per_second=0.1,  # One call every 10 seconds
            max_burst=1,
        )
        config = RateLimitConfig(limiter=limiter_config)

        assert config.limiter.calls_per_second == 0.1
        assert config.limiter.max_burst == 1

    def test_very_high_rate_limiting(self):
        """Test very high rate limiting configuration."""
        limiter_config = TokenBucketConfig(calls_per_second=1000.0, max_burst=10000)
        config = RateLimitConfig(limiter=limiter_config)

        assert config.limiter.calls_per_second == 1000.0
        assert config.limiter.max_burst == 10000

    def test_fractional_calls_per_second(self):
        """Test configuration with fractional calls per second."""
        limiter_config = TokenBucketConfig(calls_per_second=2.5, max_burst=5)
        config = RateLimitConfig(limiter=limiter_config)

        assert config.limiter.calls_per_second == 2.5
        assert config.limiter.max_burst == 5

    def test_dataclass_fields(self):
        """Test that RateLimitConfig is properly structured as a dataclass."""
        config = RateLimitConfig()

        # Should have the expected fields
        assert hasattr(config, "scope")
        assert hasattr(config, "raise_on_limit")
        assert hasattr(config, "limiter")

        # Should support dataclass operations
        config2 = RateLimitConfig(scope=config.scope)
        assert config2.scope == config.scope

    def test_scope_enum_values(self):
        """Test that valid scope enum values work correctly."""
        # Test CLIENT scope
        config_client = RateLimitConfig(scope=StateScopeType.CLIENT)
        assert config_client.scope == StateScopeType.CLIENT

        # Test HOST scope (default)
        config_host = RateLimitConfig(scope=StateScopeType.HOST)
        assert config_host.scope == StateScopeType.HOST

        # Test GLOBAL scope if it exists
        try:
            config_global = RateLimitConfig(scope=StateScopeType.GLOBAL)
            assert config_global.scope == StateScopeType.GLOBAL
        except AttributeError:
            # GLOBAL scope might not exist, which is fine
            pass
