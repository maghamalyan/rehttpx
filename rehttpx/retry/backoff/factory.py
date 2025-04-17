from . import BackOff
from .backoff import (
    FixedBackOff,
    LinearBackOff,
    RandomUniformBackOff,
    ExponentialBackOff,
)
from .config import (
    BackoffConfig,
    FixedBackOffConfig,
    LinearBackOffConfig,
    RandomUniformBackOffConfig,
    ExponentialBackOffConfig,
)


def from_config(config: BackoffConfig) -> BackOff:
    if isinstance(config, FixedBackOffConfig):
        return FixedBackOff(config)
    elif isinstance(config, LinearBackOffConfig):
        return LinearBackOff(config)
    elif isinstance(config, RandomUniformBackOffConfig):
        return RandomUniformBackOff(config)
    elif isinstance(config, ExponentialBackOffConfig):
        return ExponentialBackOff(config)
    else:
        raise ValueError(f"Unsupported backoff configuration: {config}")
