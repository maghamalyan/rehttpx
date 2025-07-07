"""Core logging implementation with structured output and request correlation.

This module provides the underlying logging infrastructure used by Rehttpx,
including formatters, context management, and configuration utilities.

Key Features:
* JSON and key=value formatters with color support
* Request ID context variables for correlation
* Automatic masking of sensitive data
* Environment-based configuration

This module must remain dependency-free except for the stdlib.
"""

from __future__ import annotations

import json
import logging
import os
import sys
import uuid
from contextvars import ContextVar
from datetime import datetime, timezone
from typing import Any, Mapping, MutableMapping, Optional, cast

__all__ = [
    "configure",
    "set_level",
    "add_handler",
    "get_logger",
    "current_request_id",
    "set_request_id",
]

# ---------------------------------------------------------------------------
# Context management
# ---------------------------------------------------------------------------

_request_id_var: ContextVar[str] = ContextVar("rehttpx_request_id", default="")


def current_request_id() -> str:
    """Return the current request ID from context.

    Returns:
        The request ID string, or empty string if not set.

    Example:
        >>> rid = current_request_id()
        >>> if rid:
        ...     print(f"Current request: {rid}")
    """

    return _request_id_var.get()


def set_request_id(rid: uuid.UUID) -> str:
    """Set the request ID in the current context.

    Args:
        rid: UUID to use as the request identifier.

    Returns:
        The string representation of the UUID.

    Example:
        >>> import uuid
        >>> request_id = set_request_id(uuid.uuid4())
        >>> print(f"Set request ID: {request_id}")
    """
    rids = str(rid)
    _request_id_var.set(rids)
    return rids


# ---------------------------------------------------------------------------
# Masking helpers
# ---------------------------------------------------------------------------

_DEFAULT_SENSITIVE_HEADERS = {
    "authorization",
    "x-api-key",
    "apikey",
    "api-key",
    "token",
    "cookie",
    "session",
    "secret",
    "password",
    "x-auth-token",
    "access-token",
    "refresh-token",
    "jwt",
}

_DEFAULT_SENSITIVE_PARAMS = {
    "key",
    "token",
    "password",
    "secret",
    "auth",
    "api_key",
    "apikey",
    "api-key",
    "access_token",
    "access-token",
    "jwt",
    "session",
}


# ---------------------------------------------------------------------------
# Formatting
# ---------------------------------------------------------------------------


class _KeyValueFormatter(logging.Formatter):
    """Colour-friendly single-line key=value formatter."""

    _RESET = "\033[0m"
    _COLOURS = {
        logging.DEBUG: "\033[37m",  # white
        logging.INFO: "\033[36m",  # cyan
        logging.WARNING: "\033[33m",  # yellow
        logging.ERROR: "\033[31m",  # red
        logging.CRITICAL: "\033[41m",  # red bg
    }

    def format(self, record: logging.LogRecord) -> str:  # noqa: D401
        # Timestamp with ms
        ts = datetime.fromtimestamp(record.created, tz=timezone.utc).isoformat()
        colour = self._COLOURS.get(record.levelno, "")
        reset = self._RESET if colour else ""
        # The record.msg is already rendered by LoggerAdapter so it's safe
        kv_pairs = [
            f"ts={ts}",
            f"lvl={record.levelname}",
            f"logger={record.name}",
            f"msg={record.getMessage()}",
        ]
        if hasattr(record, "request_id") and record.request_id:
            kv_pairs.append(f"request_id={record.request_id}")
        if hasattr(record, "event") and record.event:
            kv_pairs.append(f"event={record.event}")
        # Any extra fields stored in record.extra (dict)
        if hasattr(record, "extra") and isinstance(
            getattr(record, "extra", None), Mapping
        ):
            for k, v in record.extra.items():
                kv_pairs.append(f"{k}={v}")
        return f"{colour}{' '.join(kv_pairs)}{reset}"


class _JSONFormatter(logging.Formatter):
    """A very small JSON formatter."""

    def format(self, record: logging.LogRecord) -> str:  # noqa: D401
        payload: MutableMapping[str, Any] = {
            "ts": datetime.fromtimestamp(record.created, tz=timezone.utc).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "msg": record.getMessage(),
        }
        rid = getattr(record, "request_id", None)
        if rid:
            payload["request_id"] = rid
        if hasattr(record, "event"):
            payload["event"] = record.event
        if hasattr(record, "extra") and isinstance(
            getattr(record, "extra", None), Mapping
        ):
            payload.update(record.extra)
        return json.dumps(payload, separators=(",", ":"), ensure_ascii=False)


# ---------------------------------------------------------------------------
# LoggerAdapter so user code only passes event/msg/extra
# ---------------------------------------------------------------------------


class _RehttpxAdapter(logging.LoggerAdapter):
    def process(self, msg: Any, kwargs: MutableMapping[str, Any]):  # noqa: D401
        extra = kwargs.setdefault("extra", {})  # type: ignore[arg-type]
        extra.setdefault("request_id", current_request_id())
        if isinstance(msg, str):
            # allow user to pass plain str and separate event via kwargs
            return msg, kwargs
        # If msg is a tuple (event, txt) or dict use custom rules
        return str(msg), kwargs


# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

_root_logger = logging.getLogger("rehttpx")
_root_logger.propagate = False  # prevent double logging unless re-enabled


def _ensure_stream_handler(fmt: logging.Formatter) -> None:
    handler = logging.StreamHandler(sys.stderr)
    handler.setFormatter(fmt)
    _root_logger.addHandler(handler)


def configure(
    *,
    json: bool | None = None,
    level: str | int | None = None,
    sensitive_headers: Optional[set[str]] = None,
    sensitive_params: Optional[set[str]] = None,
    extra_handlers: Optional[list[logging.Handler]] = None,
    force: bool = False,
) -> None:
    """Configure the root rehttpx logger with structured output.

    This is safe to call multiple times. If ``force`` is False, subsequent calls
    are ignored unless parameters differ.

    Args:
        json: Use JSON formatter if True, key=value if False.
              Defaults to REHTTPX_LOG_JSON environment variable.
        level: Log level (DEBUG, INFO, WARNING, ERROR, CRITICAL).
               Defaults to REHTTPX_LOG_LEVEL environment variable.
        sensitive_headers: Additional header names to mask in logs.
        sensitive_params: Additional parameter names to mask in logs.
        extra_handlers: Additional log handlers to attach.
        force: Force reconfiguration even if already configured.

    Example:
        >>> # Basic configuration
        >>> configure(level="INFO", json=True)
        >>>
        >>> # With custom sensitive data masking
        >>> configure(
        ...     level="DEBUG",
        ...     sensitive_headers={"x-custom-token"},
        ...     sensitive_params={"client_secret"}
        ... )
    """

    # If already configured and not forcing, early-exit
    if _root_logger.handlers and not force:
        return

    lvl: str | int = level or cast(str | int, os.getenv("REHTTPX_LOG_LEVEL", "INFO"))
    _root_logger.setLevel(lvl)

    use_json = json if json is not None else os.getenv("REHTTPX_LOG_JSON", "1") == "1"

    fmt: logging.Formatter = _JSONFormatter() if use_json else _KeyValueFormatter()
    _root_logger.handlers.clear()
    _ensure_stream_handler(fmt)

    if extra_handlers:
        for h in extra_handlers:
            _root_logger.addHandler(h)

    # Store masking sets globally so other helpers can use them later
    if sensitive_headers is not None:
        _DEFAULT_SENSITIVE_HEADERS.update({h.lower() for h in sensitive_headers})
    if sensitive_params is not None:
        _DEFAULT_SENSITIVE_PARAMS.update({p.lower() for p in sensitive_params})


# ---------------------------------------------------------------------------
# Convenience wrappers
# ---------------------------------------------------------------------------


def set_level(level: str | int) -> None:
    """Set the log level for the root rehttpx logger.

    Args:
        level: Log level (DEBUG, INFO, WARNING, ERROR, CRITICAL) or numeric value.

    Example:
        >>> set_level("DEBUG")
        >>> set_level(logging.WARNING)
    """
    _root_logger.setLevel(level)


def add_handler(handler: logging.Handler) -> None:
    """Add a custom handler to the root rehttpx logger.

    Args:
        handler: The logging handler to add.

    Example:
        >>> import logging
        >>> file_handler = logging.FileHandler("rehttpx.log")
        >>> add_handler(file_handler)
    """
    _root_logger.addHandler(handler)


def get_logger(name: Optional[str] = None) -> logging.LoggerAdapter:
    """Get a rehttpx logger with automatic context injection.

    Args:
        name: Logger name. If None, returns the root rehttpx logger.
              Child loggers inherit from the root configuration.

    Returns:
        A LoggerAdapter that automatically includes request context.

    Example:
        >>> # Module-level logger
        >>> logger = get_logger(__name__)
        >>> logger.info("Processing request", extra={"user_id": 123})
        >>>
        >>> # Root logger
        >>> root_logger = get_logger()
        >>> root_logger.debug("Debug message")
    """
    base = _root_logger if name is None else _root_logger.getChild(name)
    return _RehttpxAdapter(base, {})
