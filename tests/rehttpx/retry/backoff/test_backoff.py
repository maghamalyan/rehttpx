"""Comprehensive tests for backoff algorithm implementations."""

from unittest.mock import patch

from rehttpx.retry.backoff.backoff import (
    FixedBackOff,
    LinearBackOff,
    RandomUniformBackOff,
    ExponentialBackOff,
)
from rehttpx.retry.backoff.config import (
    FixedBackOffConfig,
    LinearBackOffConfig,
    RandomUniformBackOffConfig,
    ExponentialBackOffConfig,
)


class TestFixedBackOff:
    """Test FixedBackOff strategy."""

    def test_basic_initialization(self):
        """Test basic FixedBackOff initialization."""
        config = FixedBackOffConfig(base_delay=2.0)
        backoff = FixedBackOff(config)

        assert backoff._base_delay == 2.0
        assert backoff._jitter is None

    def test_initialization_with_jitter(self):
        """Test FixedBackOff initialization with jitter."""
        config = FixedBackOffConfig(base_delay=1.5, jitter=(0.1, 0.5))
        backoff = FixedBackOff(config)

        assert backoff._base_delay == 1.5
        assert backoff._jitter == (0.1, 0.5)

    def test_next_delay_without_jitter(self):
        """Test next_delay returns constant delay without jitter."""
        config = FixedBackOffConfig(base_delay=3.0)
        backoff = FixedBackOff(config)

        # All attempts should return the same delay
        assert backoff.next_delay(0) == 3.0
        assert backoff.next_delay(1) == 3.0
        assert backoff.next_delay(5) == 3.0
        assert backoff.next_delay(10) == 3.0

    def test_next_delay_with_jitter_first_attempt(self):
        """Test next_delay on first attempt (no jitter applied)."""
        config = FixedBackOffConfig(base_delay=2.0, jitter=(0.5, 1.0))
        backoff = FixedBackOff(config)

        # First attempt (attempt=0) should not have jitter
        assert backoff.next_delay(0) == 2.0

    def test_next_delay_with_jitter_subsequent_attempts(self):
        """Test next_delay with jitter on subsequent attempts."""
        config = FixedBackOffConfig(base_delay=2.0, jitter=(0.5, 1.0))
        backoff = FixedBackOff(config)

        # Mock random.uniform to return predictable values
        with patch("random.uniform", return_value=0.7):
            delay = backoff.next_delay(1)
            assert delay == 2.7  # 2.0 + 0.7

        with patch("random.uniform", return_value=0.5):
            delay = backoff.next_delay(2)
            assert delay == 2.5  # 2.0 + 0.5

    def test_jitter_range_respected(self):
        """Test that jitter respects the specified range."""
        config = FixedBackOffConfig(base_delay=1.0, jitter=(0.1, 0.3))
        backoff = FixedBackOff(config)

        # Test multiple attempts to ensure jitter is within range
        for _ in range(100):
            delay = backoff.next_delay(1)
            assert 1.1 <= delay <= 1.3  # base_delay + jitter range

    def test_zero_base_delay(self):
        """Test FixedBackOff with zero base delay."""
        config = FixedBackOffConfig(base_delay=0.0)
        backoff = FixedBackOff(config)

        assert backoff.next_delay(0) == 0.0
        assert backoff.next_delay(1) == 0.0

    def test_negative_jitter(self):
        """Test FixedBackOff with negative jitter values."""
        config = FixedBackOffConfig(base_delay=2.0, jitter=(-0.5, 0.5))
        backoff = FixedBackOff(config)

        # Test multiple attempts to ensure jitter can be negative
        for _ in range(100):
            delay = backoff.next_delay(1)
            assert 1.5 <= delay <= 2.5  # base_delay + jitter range


class TestLinearBackOff:
    """Test LinearBackOff strategy."""

    def test_basic_initialization(self):
        """Test basic LinearBackOff initialization."""
        config = LinearBackOffConfig(base_delay=1.0, step=0.5)
        backoff = LinearBackOff(config)

        assert backoff._base_delay == 1.0
        assert backoff._step == 0.5
        assert backoff._jitter is None
        assert backoff._max is None

    def test_initialization_with_all_options(self):
        """Test LinearBackOff initialization with all options."""
        config = LinearBackOffConfig(
            base_delay=2.0, step=1.0, jitter=(0.1, 0.3), max=10.0
        )
        backoff = LinearBackOff(config)

        assert backoff._base_delay == 2.0
        assert backoff._step == 1.0
        assert backoff._jitter == (0.1, 0.3)
        assert backoff._max == 10.0

    def test_initialization_without_step_uses_base_delay(self):
        """Test that when step is None, it defaults to base_delay."""
        config = LinearBackOffConfig(base_delay=3.0, step=None)
        backoff = LinearBackOff(config)

        assert backoff._step == 3.0  # Should default to base_delay

    def test_next_delay_linear_progression_without_jitter(self):
        """Test linear delay progression without jitter."""
        config = LinearBackOffConfig(base_delay=1.0, step=0.5)
        backoff = LinearBackOff(config)

        # Linear progression: base_delay + step * attempt
        assert backoff.next_delay(0) == 1.0  # 1.0 + 0.5 * 0
        assert backoff.next_delay(1) == 1.5  # 1.0 + 0.5 * 1
        assert backoff.next_delay(2) == 2.0  # 1.0 + 0.5 * 2
        assert backoff.next_delay(3) == 2.5  # 1.0 + 0.5 * 3
        assert backoff.next_delay(10) == 6.0  # 1.0 + 0.5 * 10

    def test_next_delay_with_max_cap(self):
        """Test that delays are capped at max value."""
        config = LinearBackOffConfig(base_delay=1.0, step=2.0, max=5.0)
        backoff = LinearBackOff(config)

        assert backoff.next_delay(0) == 1.0  # 1.0 + 2.0 * 0 = 1.0
        assert backoff.next_delay(1) == 3.0  # 1.0 + 2.0 * 1 = 3.0
        assert backoff.next_delay(2) == 5.0  # 1.0 + 2.0 * 2 = 5.0 (capped)
        assert backoff.next_delay(3) == 5.0  # 1.0 + 2.0 * 3 = 7.0 -> capped to 5.0
        assert backoff.next_delay(10) == 5.0  # Always capped

    def test_next_delay_with_jitter_first_attempt(self):
        """Test next_delay on first attempt (no jitter applied)."""
        config = LinearBackOffConfig(base_delay=1.0, step=0.5, jitter=(0.1, 0.2))
        backoff = LinearBackOff(config)

        # First attempt (attempt=0) should not have jitter
        assert backoff.next_delay(0) == 1.0

    def test_next_delay_with_jitter_subsequent_attempts(self):
        """Test next_delay with jitter on subsequent attempts."""
        config = LinearBackOffConfig(base_delay=1.0, step=0.5, jitter=(0.1, 0.3))
        backoff = LinearBackOff(config)

        # Mock random.uniform to return predictable values
        with patch("random.uniform", return_value=0.2):
            delay = backoff.next_delay(1)
            assert delay == 1.7  # 1.0 + 0.5 * 1 + 0.2 = 1.7

        with patch("random.uniform", return_value=0.1):
            delay = backoff.next_delay(2)
            assert delay == 2.1  # 1.0 + 0.5 * 2 + 0.1 = 2.1

    def test_next_delay_with_jitter_and_max_cap(self):
        """Test that jitter is applied before max cap."""
        config = LinearBackOffConfig(
            base_delay=2.0, step=1.0, jitter=(0.0, 1.0), max=4.0
        )
        backoff = LinearBackOff(config)

        # Mock random.uniform to return high jitter
        with patch("random.uniform", return_value=0.9):
            delay = backoff.next_delay(2)
            # 2.0 + 1.0 * 2 + 0.9 = 4.9, but capped at 4.0
            assert delay == 4.0

    def test_zero_step_size(self):
        """Test LinearBackOff with zero step size."""
        config = LinearBackOffConfig(base_delay=2.0, step=0.0)
        backoff = LinearBackOff(config)

        # Should act like fixed backoff when step is 0
        assert backoff.next_delay(0) == 2.0
        assert backoff.next_delay(1) == 2.0
        assert backoff.next_delay(5) == 2.0

    def test_negative_step_size(self):
        """Test LinearBackOff with negative step size."""
        config = LinearBackOffConfig(base_delay=5.0, step=-1.0)
        backoff = LinearBackOff(config)

        # Delays should decrease with negative step
        assert backoff.next_delay(0) == 5.0  # 5.0 + (-1.0) * 0
        assert backoff.next_delay(1) == 4.0  # 5.0 + (-1.0) * 1
        assert backoff.next_delay(2) == 3.0  # 5.0 + (-1.0) * 2


class TestRandomUniformBackOff:
    """Test RandomUniformBackOff strategy."""

    def test_basic_initialization(self):
        """Test basic RandomUniformBackOff initialization."""
        config = RandomUniformBackOffConfig(
            base_delay=1.0, min_delay=0.5, max_delay=3.0
        )
        backoff = RandomUniformBackOff(config)

        assert backoff._base_delay == 1.0
        assert backoff._min_delay == 0.5
        assert backoff._max_delay == 3.0

    def test_next_delay_first_attempt_returns_base_delay(self):
        """Test that first attempt returns base delay."""
        config = RandomUniformBackOffConfig(
            base_delay=2.0, min_delay=0.1, max_delay=5.0
        )
        backoff = RandomUniformBackOff(config)

        assert backoff.next_delay(0) == 2.0

    def test_next_delay_subsequent_attempts_use_random(self):
        """Test that subsequent attempts use random delay."""
        config = RandomUniformBackOffConfig(
            base_delay=1.0, min_delay=2.0, max_delay=4.0
        )
        backoff = RandomUniformBackOff(config)

        # Mock random.uniform to return predictable values
        with patch("random.uniform", return_value=2.5):
            delay = backoff.next_delay(1)
            assert delay == 2.5

        with patch("random.uniform", return_value=3.8):
            delay = backoff.next_delay(2)
            assert delay == 3.8

    def test_random_delay_range_respected(self):
        """Test that random delays respect the specified range."""
        config = RandomUniformBackOffConfig(
            base_delay=0.0, min_delay=1.0, max_delay=3.0
        )
        backoff = RandomUniformBackOff(config)

        # Test multiple attempts to ensure random delays are within range
        for attempt in range(1, 100):
            delay = backoff.next_delay(attempt)
            assert 1.0 <= delay <= 3.0

    def test_zero_base_delay(self):
        """Test RandomUniformBackOff with zero base delay."""
        config = RandomUniformBackOffConfig(
            base_delay=0.0, min_delay=0.5, max_delay=2.0
        )
        backoff = RandomUniformBackOff(config)

        assert backoff.next_delay(0) == 0.0

        # Subsequent attempts should still be random within range
        for attempt in range(1, 10):
            delay = backoff.next_delay(attempt)
            assert 0.5 <= delay <= 2.0

    def test_same_min_max_delay(self):
        """Test RandomUniformBackOff when min and max delays are the same."""
        config = RandomUniformBackOffConfig(
            base_delay=1.0, min_delay=2.5, max_delay=2.5
        )
        backoff = RandomUniformBackOff(config)

        assert backoff.next_delay(0) == 1.0  # Base delay for first attempt

        # All subsequent attempts should return the same value
        for attempt in range(1, 10):
            assert backoff.next_delay(attempt) == 2.5


class TestExponentialBackOff:
    """Test ExponentialBackOff strategy."""

    def test_basic_initialization(self):
        """Test basic ExponentialBackOff initialization."""
        config = ExponentialBackOffConfig(base_delay=1.0)
        backoff = ExponentialBackOff(config)

        assert backoff._base_delay == 1.0
        assert backoff._base == 2.0  # Default base
        assert backoff._jitter is None
        assert backoff._max is None

    def test_initialization_with_all_options(self):
        """Test ExponentialBackOff initialization with all options."""
        config = ExponentialBackOffConfig(
            base_delay=0.5, base=3.0, jitter=(0.1, 0.5), max=60.0
        )
        backoff = ExponentialBackOff(config)

        assert backoff._base_delay == 0.5
        assert backoff._base == 3.0
        assert backoff._jitter == (0.1, 0.5)
        assert backoff._max == 60.0

    def test_initialization_with_none_base_uses_default(self):
        """Test that when base is None, it defaults to 2.0."""
        config = ExponentialBackOffConfig(base_delay=1.0, base=None)
        backoff = ExponentialBackOff(config)

        assert backoff._base == 2.0  # Should default to 2.0

    def test_next_delay_exponential_progression_without_jitter(self):
        """Test exponential delay progression without jitter."""
        config = ExponentialBackOffConfig(base_delay=1.0, base=2.0)
        backoff = ExponentialBackOff(config)

        # Exponential progression: base_delay * base^attempt
        assert backoff.next_delay(0) == 1.0  # 1.0 * 2^0 = 1.0
        assert backoff.next_delay(1) == 2.0  # 1.0 * 2^1 = 2.0
        assert backoff.next_delay(2) == 4.0  # 1.0 * 2^2 = 4.0
        assert backoff.next_delay(3) == 8.0  # 1.0 * 2^3 = 8.0
        assert backoff.next_delay(4) == 16.0  # 1.0 * 2^4 = 16.0

    def test_next_delay_with_custom_base(self):
        """Test exponential progression with custom base."""
        config = ExponentialBackOffConfig(base_delay=0.5, base=3.0)
        backoff = ExponentialBackOff(config)

        assert backoff.next_delay(0) == 0.5  # 0.5 * 3^0 = 0.5
        assert backoff.next_delay(1) == 1.5  # 0.5 * 3^1 = 1.5
        assert backoff.next_delay(2) == 4.5  # 0.5 * 3^2 = 4.5
        assert backoff.next_delay(3) == 13.5  # 0.5 * 3^3 = 13.5

    def test_next_delay_with_max_cap(self):
        """Test that delays are capped at max value."""
        config = ExponentialBackOffConfig(base_delay=2.0, base=2.0, max=10.0)
        backoff = ExponentialBackOff(config)

        assert backoff.next_delay(0) == 2.0  # 2.0 * 2^0 = 2.0
        assert backoff.next_delay(1) == 4.0  # 2.0 * 2^1 = 4.0
        assert backoff.next_delay(2) == 8.0  # 2.0 * 2^2 = 8.0
        assert backoff.next_delay(3) == 10.0  # 2.0 * 2^3 = 16.0 -> capped to 10.0
        assert backoff.next_delay(4) == 10.0  # 2.0 * 2^4 = 32.0 -> capped to 10.0
        assert backoff.next_delay(10) == 10.0  # Always capped

    def test_next_delay_with_jitter_first_attempt(self):
        """Test next_delay on first attempt (no jitter applied)."""
        config = ExponentialBackOffConfig(base_delay=1.0, base=2.0, jitter=(0.1, 0.3))
        backoff = ExponentialBackOff(config)

        # First attempt (attempt=0) should not have jitter
        assert backoff.next_delay(0) == 1.0

    def test_next_delay_with_jitter_subsequent_attempts(self):
        """Test next_delay with jitter on subsequent attempts."""
        config = ExponentialBackOffConfig(base_delay=1.0, base=2.0, jitter=(0.1, 0.5))
        backoff = ExponentialBackOff(config)

        # Mock random.uniform to return predictable values
        with patch("random.uniform", return_value=0.3):
            delay = backoff.next_delay(1)
            assert delay == 2.3  # 1.0 * 2^1 + 0.3 = 2.3

        with patch("random.uniform", return_value=0.2):
            delay = backoff.next_delay(2)
            assert delay == 4.2  # 1.0 * 2^2 + 0.2 = 4.2

    def test_next_delay_with_jitter_and_max_cap(self):
        """Test that jitter is applied before max cap."""
        config = ExponentialBackOffConfig(
            base_delay=2.0, base=2.0, jitter=(0.0, 2.0), max=10.0
        )
        backoff = ExponentialBackOff(config)

        # Mock random.uniform to return high jitter
        with patch("random.uniform", return_value=1.5):
            delay = backoff.next_delay(3)
            # 2.0 * 2^3 + 1.5 = 16.0 + 1.5 = 17.5, but capped at 10.0
            assert delay == 10.0

    def test_zero_base_delay(self):
        """Test ExponentialBackOff with zero base delay."""
        config = ExponentialBackOffConfig(base_delay=0.0, base=2.0)
        backoff = ExponentialBackOff(config)

        # All delays should be 0 when base_delay is 0
        assert backoff.next_delay(0) == 0.0
        assert backoff.next_delay(1) == 0.0
        assert backoff.next_delay(5) == 0.0

    def test_base_one_acts_like_fixed_backoff(self):
        """Test ExponentialBackOff with base=1.0 acts like fixed backoff."""
        config = ExponentialBackOffConfig(base_delay=3.0, base=1.0)
        backoff = ExponentialBackOff(config)

        # Should act like fixed backoff when base is 1
        assert backoff.next_delay(0) == 3.0
        assert backoff.next_delay(1) == 3.0
        assert backoff.next_delay(5) == 3.0

    def test_fractional_base(self):
        """Test ExponentialBackOff with fractional base (decreasing delays)."""
        config = ExponentialBackOffConfig(base_delay=8.0, base=0.5)
        backoff = ExponentialBackOff(config)

        # Delays should decrease with fractional base
        assert backoff.next_delay(0) == 8.0  # 8.0 * 0.5^0 = 8.0
        assert backoff.next_delay(1) == 4.0  # 8.0 * 0.5^1 = 4.0
        assert backoff.next_delay(2) == 2.0  # 8.0 * 0.5^2 = 2.0
        assert backoff.next_delay(3) == 1.0  # 8.0 * 0.5^3 = 1.0


class TestBackOffEdgeCases:
    """Test edge cases and boundary conditions for all backoff strategies."""

    def test_very_large_attempt_numbers(self):
        """Test backoff strategies with very large attempt numbers."""
        # Exponential backoff should be capped to prevent overflow
        exp_config = ExponentialBackOffConfig(base_delay=1.0, base=2.0, max=1000.0)
        exp_backoff = ExponentialBackOff(exp_config)

        delay = exp_backoff.next_delay(100)  # Very large attempt
        assert delay == 1000.0  # Should be capped

        # Linear backoff with large attempts
        linear_config = LinearBackOffConfig(base_delay=1.0, step=0.1, max=50.0)
        linear_backoff = LinearBackOff(linear_config)

        delay = linear_backoff.next_delay(1000)
        assert delay == 50.0  # Should be capped

    def test_negative_attempt_numbers(self):
        """Test backoff strategies with negative attempt numbers."""
        configs_and_backoffs = [
            (FixedBackOffConfig(base_delay=2.0), FixedBackOff),
            (LinearBackOffConfig(base_delay=2.0, step=1.0), LinearBackOff),
            (
                RandomUniformBackOffConfig(
                    base_delay=2.0, min_delay=1.0, max_delay=3.0
                ),
                RandomUniformBackOff,
            ),
            (ExponentialBackOffConfig(base_delay=2.0, base=2.0), ExponentialBackOff),
        ]

        for config, backoff_class in configs_and_backoffs:
            backoff = backoff_class(config)

            # All should handle negative attempts gracefully
            # The exact behavior may vary, but shouldn't crash
            try:
                delay = backoff.next_delay(-1)
                assert delay >= 0  # Delay should not be negative
            except (ValueError, ZeroDivisionError):
                # Some implementations might raise errors for negative attempts
                pass

    def test_jitter_with_extreme_values(self):
        """Test jitter handling with extreme values."""
        # Very large jitter range
        config = FixedBackOffConfig(base_delay=1.0, jitter=(-100.0, 100.0))
        backoff = FixedBackOff(config)

        # Should handle large jitter ranges
        for _ in range(10):
            delay = backoff.next_delay(1)
            assert -99.0 <= delay <= 101.0  # base_delay + jitter range

    def test_backoff_with_zero_and_negative_delays(self):
        """Test backoff strategies that might produce zero or negative delays."""
        # Linear backoff with negative step that could go below zero
        config = LinearBackOffConfig(base_delay=2.0, step=-1.0)
        backoff = LinearBackOff(config)

        assert backoff.next_delay(0) == 2.0  # 2.0 + (-1.0) * 0
        assert backoff.next_delay(1) == 1.0  # 2.0 + (-1.0) * 1
        assert backoff.next_delay(2) == 0.0  # 2.0 + (-1.0) * 2
        assert backoff.next_delay(3) == -1.0  # 2.0 + (-1.0) * 3 (negative delay)

    def test_performance_with_many_attempts(self):
        """Test that backoff calculations are efficient for many attempts."""
        config = ExponentialBackOffConfig(base_delay=0.1, base=1.1, max=60.0)
        backoff = ExponentialBackOff(config)

        # Should be able to calculate delays for many attempts quickly
        for attempt in range(1000):
            delay = backoff.next_delay(attempt)
            assert delay <= 60.0  # Should be capped
            assert delay >= 0.1  # Should not go below base_delay


class TestBackOffIntegration:
    """Integration tests for backoff strategies."""

    def test_backoff_strategies_with_real_random(self):
        """Test backoff strategies with real random values (not mocked)."""
        # Test that jitter produces varied results
        config = ExponentialBackOffConfig(base_delay=1.0, base=2.0, jitter=(0.0, 1.0))
        backoff = ExponentialBackOff(config)

        delays = [backoff.next_delay(2) for _ in range(100)]

        # All delays should be within expected range
        for delay in delays:
            assert 4.0 <= delay <= 5.0  # 1.0 * 2^2 + jitter(0.0, 1.0)

        # Should have some variation due to jitter
        unique_delays = set(delays)
        assert len(unique_delays) > 10  # Should have many different values

    def test_different_backoff_strategies_produce_different_patterns(self):
        """Test that different backoff strategies produce different delay patterns."""
        # Configure similar base delays but different strategies
        fixed = FixedBackOff(FixedBackOffConfig(base_delay=2.0))
        linear = LinearBackOff(LinearBackOffConfig(base_delay=2.0, step=1.0))
        exponential = ExponentialBackOff(
            ExponentialBackOffConfig(base_delay=2.0, base=2.0)
        )

        # Compare delay patterns over several attempts
        for attempt in range(5):
            fixed_delay = fixed.next_delay(attempt)
            linear_delay = linear.next_delay(attempt)
            exp_delay = exponential.next_delay(attempt)

            if attempt == 0:
                # First attempt should be the same for all
                assert fixed_delay == linear_delay == exp_delay == 2.0
            elif attempt >= 2:
                # Later attempts should show clear differences
                assert fixed_delay == 2.0  # Always constant
                assert linear_delay == 2.0 + 1.0 * attempt  # Linear growth
                assert exp_delay == 2.0 * (2.0**attempt)  # Exponential growth

                # Exponential should be largest, then linear, then fixed
                assert exp_delay > linear_delay > fixed_delay

    def test_backoff_strategies_realistic_usage(self):
        """Test backoff strategies in realistic retry scenarios."""
        # Simulate a realistic exponential backoff for API retries
        config = ExponentialBackOffConfig(
            base_delay=0.1,  # Start with 100ms
            base=2.0,
            max=30.0,  # Cap at 30 seconds
            jitter=(0.0, 0.1),  # Up to 100ms jitter
        )
        backoff = ExponentialBackOff(config)

        delays = []
        for attempt in range(11):
            delay = backoff.next_delay(attempt)
            delays.append(delay)

        # Verify realistic progression
        assert delays[0] == 0.1  # First attempt: 100ms
        assert 0.2 <= delays[1] <= 0.3  # Second: ~200ms + jitter
        assert 0.4 <= delays[2] <= 0.5  # Third: ~400ms + jitter

        # Later attempts should be capped at 30 seconds
        # With base_delay=0.1 and base=2.0, cap is reached at attempt 9
        assert delays[8] < 30.0  # Still growing at attempt 8
        assert delays[10] == 30.0  # Capped at attempt 10
