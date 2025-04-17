from dataclasses import dataclass
from typing import Optional, Tuple


@dataclass
class FixedBackOffConfig:
    base_delay: float = 0.0
    jitter: Optional[Tuple[float, float]] = None


@dataclass
class LinearBackOffConfig:
    base_delay: float = 0.0
    step: Optional[float] = None
    jitter: Optional[Tuple[float, float]] = None
    max: Optional[float] = None


@dataclass
class RandomUniformBackOffConfig:
    base_delay: float = 0.0
    min_delay: float = 0.0
    max_delay: float = 1.0


@dataclass
class ExponentialBackOffConfig:
    base_delay: float = 0.0
    base: Optional[float] = 2.0
    jitter: Optional[Tuple[float, float]] = None
    max: Optional[float] = None


BackoffConfig = (
    FixedBackOffConfig
    | LinearBackOffConfig
    | RandomUniformBackOffConfig
    | ExponentialBackOffConfig
)
