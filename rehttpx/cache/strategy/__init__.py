"""
Strategy pattern implementations for cache policies.

This module defines protocols and implementations for caching strategies,
allowing customizable caching behaviors through a strategy pattern.
"""

from .default import DefaultCacheStrategy
from .interface import CacheStrategy

__all__ = ["CacheStrategy", "DefaultCacheStrategy"]
