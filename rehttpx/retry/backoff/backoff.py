import random
from .config import (
    FixedBackOffConfig,
    LinearBackOffConfig,
    RandomUniformBackOffConfig,
    ExponentialBackOffConfig,
)
from .interface import BackOff


class FixedBackOff(BackOff):
    def __init__(self, config: FixedBackOffConfig):
        self._base_delay = config.base_delay
        self._jitter = config.jitter

    def next_delay(self, attempt: int) -> float:
        delay = self._base_delay
        if attempt > 0 and self._jitter:
            delay += random.uniform(self._jitter[0], self._jitter[1])
        return delay


class LinearBackOff(BackOff):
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
