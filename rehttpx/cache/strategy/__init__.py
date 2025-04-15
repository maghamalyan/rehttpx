"""
Strategy pattern implementations for cache policies.

This module defines protocols and implementations for caching strategies,
allowing customizable caching behaviors through a strategy pattern.
"""

from .interface import CacheStrategy
from .default import DefaultCacheStrategy

__all__ = ["CacheStrategy", "DefaultCacheStrategy"]
