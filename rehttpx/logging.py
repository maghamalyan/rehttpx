"""
Logging utilities for the rehttpx library.

This module provides standardized logging functions for HTTP request/response cycles
and middleware events. It includes support for:
- Structured logging with consistent formatting
- Request/response lifecycle event logging
- Error condition logging with appropriate severity levels
- Middleware event logging
- Sensitive data masking for headers and other fields
- Request ID tracking through the entire request lifecycle

The logging functions ensure consistent log messages across the library while
providing appropriate log levels based on the event type and HTTP status codes.

Log Levels Used:
- DEBUG: Detailed trace information (request/response bodies, headers, etc.)
- INFO: Normal operation events (successful requests, cache hits)
- WARNING: Expected error conditions (4xx client errors, rate limiting)
- ERROR: Unexpected error conditions (5xx server errors, network failures)

Sensitive Data Handling:
- Headers in DEFAULT_SENSITIVE_HEADERS are automatically masked
- Request and response bodies are truncated but not scanned for sensitive data
- URLs are logged in full, including query parameters

Configuration:
By default, the logger is set to INFO level. To see more detailed logs, configure
your application's logging to set the "rehttpx" logger to DEBUG level.
"""

import logging
import uuid
from typing import Any, Dict, Set

# Create the logger
logger = logging.getLogger("rehttpx")

# Default log level - applications should configure this as needed
logger.setLevel(logging.INFO)

# Headers that should be masked in logs
DEFAULT_SENSITIVE_HEADERS = {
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

# Query parameter names that should be masked in URLs
DEFAULT_SENSITIVE_PARAMS = {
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


def _format_log_message(request_id: uuid.UUID, message: str) -> str:
    """Format a log message with the request ID.

    Args:
        request_id: Unique request identifier
        message: Log message

    Returns:
        Formatted log message with request ID prefix
    """
    return f"[{request_id}] {message}"


def _mask_sensitive_values(
    data: Dict[str, Any], sensitive_keys: Set[str]
) -> Dict[str, Any]:
    """Mask sensitive values in a dictionary.

    Args:
        data: Dictionary containing potentially sensitive data
        sensitive_keys: Set of keys to mask (case-insensitive)

    Returns:
        Dictionary with sensitive values masked
    """
    if not data:
        return {}

    masked: Dict[str, Any] = {}
    sensitive_keys_lower = {k.lower() for k in sensitive_keys}

    for key, value in data.items():
        if key.lower() in sensitive_keys_lower:
            masked[key] = "***MASKED***"
        elif isinstance(value, dict):
            # Recursively mask nested dictionaries
            masked[key] = _mask_sensitive_values(value, sensitive_keys)
        else:
            masked[key] = value

    return masked
