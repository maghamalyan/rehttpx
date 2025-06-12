import logging
import uuid
from typing import Optional, Set

from .exceptions import HTTPError, RequestTimeoutError, NetworkError
from rehttpx.logging import logger, _format_log_message
from rehttpx.client.logging import _sanitize_url
from ..client.request import Request


def log_http_error(
    request_id: uuid.UUID,
    request: Request,
    error: HTTPError,
    error_type_name: str,
    sensitive_params: Optional[Set[str]] = None,
):
    """Log an HTTPError that occurred during the request or response handling.

    Args:
        request_id: Request ID
        request: Request context
        error: HTTP error
        error_type_name: Name of the error type
        sensitive_params: Custom set of query params to mask in URLs
    """
    # Get URL from context or use a default
    url = request.url_str if request else "(unknown URL)"
    sanitized_url = _sanitize_url(url, sensitive_params)

    # Format basic error message
    base_message = f"{error_type_name} for {sanitized_url}: {error.message}"
    if error.status_code is not None:
        base_message = f"{error_type_name} {error.status_code} for {sanitized_url}: {error.message}"

    # Log at appropriate level based on error type
    if isinstance(error, RequestTimeoutError):
        # Timeout errors are WARNING level
        logger.warning(
            _format_log_message(request_id, f"Timeout error: {base_message}")
        )
    elif isinstance(error, NetworkError):
        # Network errors are ERROR level
        logger.error(_format_log_message(request_id, f"Network error: {base_message}"))
    elif error.status_code is not None:
        # Determine log level based on status code
        level = logging.WARNING if 400 <= error.status_code < 500 else logging.ERROR
        logger.log(
            level,
            _format_log_message(request_id, f"HTTP error: {base_message}"),
        )
    else:
        # General HTTPError or other unexpected errors are ERROR level
        logger.error(_format_log_message(request_id, f"Error: {base_message}"))
