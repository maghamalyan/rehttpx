"""Rehttpx HTTP client implementation.

This package contains the main :class:`ReClient` class, which provides
an enhanced HTTP client with built-in retry, caching, rate limiting,
and middleware support.
"""

from .client import ReClient
from .api import (
    delete,
    get,
    head,
    options,
    patch,
    post,
    put,
    request,
)

__all__ = [
    "ReClient",
    # API functions
    "delete",
    "get",
    "head",
    "options",
    "patch",
    "post",
    "put",
    "request",
]
