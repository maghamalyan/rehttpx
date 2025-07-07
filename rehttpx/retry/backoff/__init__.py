"""Backoff algorithm implementations and interfaces.

This subpackage provides backoff algorithms used by the Rehttpx retry system
to calculate delays between retry attempts. The primary implementation is
exponential backoff with jitter to prevent thundering herd problems.

Components:
* :class:`BackOff` - Protocol defining the backoff algorithm interface
* :class:`ExponentialBackOff` - Exponential backoff with jitter implementation
"""

from .interface import BackOff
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

__all__ = [
    "BackOff",
    "FixedBackOff",
    "LinearBackOff",
    "RandomUniformBackOff",
    "ExponentialBackOff",
    "BackoffConfig",
    "FixedBackOffConfig",
    "LinearBackOffConfig",
    "RandomUniformBackOffConfig",
    "ExponentialBackOffConfig",
]
