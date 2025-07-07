"""Retry strategy implementations and interfaces.

This subpackage provides the core retry decision-making logic and protocols
used by the Rehttpx retry system. Retry strategies determine when and how
requests should be retried based on failures, responses, and attempt counts.

Components:
* :class:`RetryStrategy` - Protocol defining the retry strategy interface
* :class:`DefaultRetryStrategy` - Standard retry strategy implementation
"""

from .interface import RetryStrategy
from .default import DefaultRetryStrategy

__all__ = ["RetryStrategy", "DefaultRetryStrategy"]
