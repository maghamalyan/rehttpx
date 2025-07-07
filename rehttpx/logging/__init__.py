"""Rehttpx structured logging utilities.

This package provides production-ready logging for HTTP operations with:

* **Structured output** - JSON or key=value formats
* **Request correlation** - Automatic request ID tracking
* **Security** - Automatic masking of sensitive headers/params
* **Context-aware** - Rich metadata for debugging

Quick Start
-----------
Configure logging once at application startup::

    >>> import rehttpx.logging
    >>> rehttpx.logging.configure(level="INFO", json=True)

Get loggers in your modules::

    >>> logger = rehttpx.logging.get_logger(__name__)
    >>> logger.info("Processing request", extra={"user_id": 123})

Request correlation is handled automatically by ReClient::

    >>> async with ReClient() as client:
    ...     # All logs within this request will share the same request_id
    ...     response = await client.get("https://api.example.com")

Configuration
-------------
Environment variables:

* ``REHTTPX_LOG_LEVEL`` - Log level (default: INFO)
* ``REHTTPX_LOG_JSON`` - Use JSON format (default: 1)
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
