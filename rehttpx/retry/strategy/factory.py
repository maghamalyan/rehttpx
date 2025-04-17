from ..config import RetryConfig
from .interface import RetryStrategy
from ..strategy.default import DefaultRetryStrategy


def from_config(config: RetryConfig) -> RetryStrategy:
    return DefaultRetryStrategy(config)
