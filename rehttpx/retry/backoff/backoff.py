"""Backoff algorithm implementations for retry delay calculation.

This module provides concrete implementations of various backoff strategies
used by the Rehttpx retry system. Each implementation follows the BackOff
protocol and provides different delay calculation approaches suitable for
different failure scenarios and recovery patterns.

Available Strategies:
* FixedBackOff - Constant delay between retry attempts
* LinearBackOff - Linearly increasing delay with optional jitter
* RandomUniformBackOff - Random delay within specified bounds
* ExponentialBackOff - Exponentially increasing delay with jitter support
"""

import random
from .config import (
    FixedBackOffConfig,
    LinearBackOffConfig,
    RandomUniformBackOffConfig,
    ExponentialBackOffConfig,
)
from .interface import BackOff


class FixedBackOff(BackOff):
    """Fixed delay backoff strategy.

    This strategy uses a constant delay between all retry attempts,
    optionally with jitter to prevent synchronized retry storms.
    Suitable for scenarios where consistent timing is preferred.

    Features:
    * Constant delay between attempts
    * Optional jitter for randomization
    * Simple and predictable timing
    """

    def __init__(self, config: FixedBackOffConfig):
        self._base_delay = config.base_delay
        self._jitter = config.jitter

    def next_delay(self, attempt: int) -> float:
        delay = self._base_delay
        if attempt > 0 and self._jitter:
            delay += random.uniform(self._jitter[0], self._jitter[1])
        return delay


class LinearBackOff(BackOff):
    """Linear backoff strategy with configurable step size.

    This strategy increases delay linearly with each attempt, providing
    a gradual increase in wait time. Includes support for maximum delay
    caps and jitter injection for load distribution.

    Features:
    * Linear delay increase with configurable step size
    * Maximum delay cap to prevent excessive waits
    * Optional jitter for randomization
    * Predictable delay progression
    """

    def __init__(self, config: LinearBackOffConfig):
        self._base_delay = config.base_delay
        self._step = config.step if config.step is not None else config.base_delay
        self._jitter = config.jitter
        self._max = config.max

    def next_delay(self, attempt: int) -> float:
        delay = self._base_delay + self._step * attempt
        if attempt > 0 and self._jitter:
            delay += random.uniform(self._jitter[0], self._jitter[1])
        if self._max is not None:
            delay = min(delay, self._max)
        return delay


class RandomUniformBackOff(BackOff):
    """Random uniform delay backoff strategy.

    This strategy uses random delays within specified bounds for retry
    attempts (except the first). Useful for scenarios where unpredictable
    timing helps avoid systematic load patterns.

    Features:
    * Random delay within configurable bounds
    * Fixed delay for first attempt
    * Helps distribute load randomly
    * Prevents synchronized retry patterns
    """

    def __init__(self, config: RandomUniformBackOffConfig):
        self._base_delay = config.base_delay
        self._min_delay = config.min_delay
        self._max_delay = config.max_delay

    def next_delay(self, attempt: int) -> float:
        if attempt == 0:
            return self._base_delay
        else:
            return random.uniform(self._min_delay, self._max_delay)


class ExponentialBackOff(BackOff):
    """Exponential backoff strategy with jitter support.

    This strategy implements exponential backoff where delays increase
    exponentially with each attempt. This is the most common and effective
    backoff strategy for handling transient failures, as it quickly backs
    off from failing services while allowing for quick recovery.

    Features:
    * Exponential delay increase (base^attempt * base_delay)
    * Configurable base multiplier (default: 2.0)
    * Maximum delay cap to prevent excessive waits
    * Optional jitter for load distribution
    * Industry-standard approach for retry backoff

    Formula: delay = min(base_delay * base^attempt + jitter, max_delay)
    """

    def __init__(self, config: ExponentialBackOffConfig):
        self._base_delay = config.base_delay
        self._base = config.base if config.base is not None else 2.0
        self._jitter = config.jitter
        self._max = config.max

    def next_delay(self, attempt: int) -> float:
        delay = self._base_delay * (self._base**attempt)
        if attempt > 0 and self._jitter:
            delay += random.uniform(self._jitter[0], self._jitter[1])
        if self._max is not None:
            delay = min(delay, self._max)
        return delay
