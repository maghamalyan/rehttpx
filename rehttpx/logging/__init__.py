"""Internal logging infrastructure for rehttpx.

This sub-package is *not* part of the public API. End-users should import
``rehttpx.logging`` which re-exports the public helpers.
"""

from .core import (
    configure,
    set_level,
    add_handler,
    get_logger,
    current_request_id,
    set_request_id,
)


# Handy root-level logger (inherits from ``rehttpx`` hierarchy).
logger = get_logger()

__all__ = [
    "configure",
    "set_level",
    "add_handler",
    "get_logger",
    "current_request_id",
    "set_request_id",
    "logger",
]
