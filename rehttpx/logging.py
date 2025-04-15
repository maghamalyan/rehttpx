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

import json
import logging
from typing import Any, Dict, Optional, Set
from urllib.parse import urlparse, parse_qs, urlencode, urlunparse

from .errors import HTTPError, NetworkError, RequestTimeoutError
from .middleware.context import RequestContext
from .client.request import Request
from .client.response import Response

# Create the logger
logger = logging.getLogger("rehttpx")

# Default log level - applications should configure this as needed
logger.setLevel(logging.INFO)

# Maximum lengths for truncation
MAX_BODY_LENGTH = 1000
MAX_ERROR_BODY_LENGTH = 500

LOG_REQUEST_START = "HTTP Request: {method} {url}"
LOG_REQUEST_COMPLETE = (
    "HTTP Response: {status_code} {method} {url} ({duration:.2f}ms){redirects}"
)
LOG_REQUEST_ERROR = "HTTP Error: {error_type} {url}"

LOG_RETRY_ATTEMPT = "Retry {attempt}/{max_retries}: {url}"
LOG_CACHE_HIT = "Cache hit: {url}"
LOG_CACHE_MISS = "Cache miss: {url}"
LOG_RATE_LIMIT = "Rate limited: {url} (delay={delay:.2f}ms)"
LOG_CIRCUIT_BREAKER = "Circuit breaker {state}: {host}"

LOG_MIDDLEWARE_ERROR = "Middleware error in {middleware}: {error}"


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


def _format_log_message(request_id: str, message: str) -> str:
    """Format a log message with the request ID.

    Args:
        request_id: Unique request identifier
        message: Log message

    Returns:
        Formatted log message with request ID prefix
    """
    return f"[{request_id}] {message}"


def _sanitize_url(url: str, sensitive_params: Optional[Set[str]] = None) -> str:
    """Sanitize a URL by masking sensitive query parameters.

    Args:
        url: The URL to sanitize
        sensitive_params: Custom set of query parameter names to mask

    Returns:
        Sanitized URL with sensitive query parameters masked
    """
    if not sensitive_params:
        sensitive_params = DEFAULT_SENSITIVE_PARAMS

    sensitive_params_lower = {p.lower() for p in sensitive_params}

    try:
        # Parse URL components
        parsed = urlparse(url)

        # If no query parameters, return URL as is
        if not parsed.query:
            return url

        # Parse query parameters
        params = parse_qs(parsed.query)

        # Mask sensitive parameters
        for param in list(params.keys()):
            if param.lower() in sensitive_params_lower:
                params[param] = ["***MASKED***"] * len(params[param])

        # Rebuild the URL with masked parameters
        sanitized_query = urlencode(params, doseq=True)
        sanitized_url = urlunparse(
            (
                parsed.scheme,
                parsed.netloc,
                parsed.path,
                parsed.params,
                sanitized_query,
                parsed.fragment,
            )
        )

        return sanitized_url
    except Exception:
        # If URL parsing fails, return original URL
        return url


def _truncate_body(body: str, max_length: int = MAX_BODY_LENGTH) -> str:
    """Truncate a body string if it's too long.

    Args:
        body: The body string to truncate
        max_length: Maximum length before truncation

    Returns:
        Truncated body string with ellipsis if needed
    """
    if len(body) > max_length:
        return body[:max_length] + "..."
    return body


def log_request_start(
    request_id: str,
    method: str,
    url: str,
    headers: Optional[Dict[str, str]] = None,
    params: Optional[Dict[str, Any]] = None,
    body: Optional[Any] = None,
    sensitive_headers: Optional[Set[str]] = None,
    sensitive_params: Optional[Set[str]] = None,
) -> None:
    """Log the start of an HTTP request.

    Args:
        request_id: Unique request identifier
        method: HTTP method
        url: Request URL
        headers: Request headers
        params: Query parameters
        body: Request body
        sensitive_headers: Custom set of headers to mask
        sensitive_params: Custom set of query params to mask in URLs
    """
    # Only perform expensive operations if DEBUG logging is enabled
    if not logger.isEnabledFor(logging.DEBUG):
        return

    # Sanitize URL to mask sensitive query parameters
    sanitized_url = _sanitize_url(url, sensitive_params)

    # Log basic request information
    logger.debug(
        _format_log_message(
            request_id, LOG_REQUEST_START.format(method=method, url=sanitized_url)
        )
    )

    # Log query parameters if provided
    if params:
        # Mask sensitive parameters
        masked_params = _mask_sensitive_values(
            params, sensitive_params or DEFAULT_SENSITIVE_PARAMS
        )
        logger.debug(
            _format_log_message(request_id, f"Request params: {masked_params}")
        )

    # Log headers if provided
    if headers:
        masked_headers = _mask_sensitive_values(
            headers, sensitive_headers or DEFAULT_SENSITIVE_HEADERS
        )
        logger.debug(
            _format_log_message(request_id, f"Request headers: {masked_headers}")
        )

    # Log body if provided
    if body:
        # Convert body to string representation
        if not isinstance(body, (str, bytes)):
            try:
                body_str = json.dumps(body)
            except TypeError:
                body_str = str(body)
        else:
            body_str = (
                body
                if isinstance(body, str)
                else body.decode("utf-8", errors="replace")
            )

        # Truncate if too long
        body_str = _truncate_body(body_str)

        logger.debug(_format_log_message(request_id, f"Request body: {body_str}"))


def log_request_complete(
    request_id: str,
    method: str,
    url: str,
    status_code: int,
    duration_ms: float,
    response_body: Optional[str] = None,
    response_headers: Optional[Dict[str, str]] = None,
    sensitive_headers: Optional[Set[str]] = None,
    sensitive_params: Optional[Set[str]] = None,
    redirects: str = "",
) -> None:
    """Log the completion of an HTTP request.

    Args:
        request_id: Unique request identifier
        method: HTTP method
        url: Request URL
        status_code: Response status code
        duration_ms: Request duration in milliseconds
        response_body: Response body
        response_headers: Response headers
        sensitive_headers: Custom set of headers to mask
        sensitive_params: Custom set of query params to mask in URLs
        redirects: Information about redirects that occurred during the request
    """
    # Sanitize URL to mask sensitive query parameters
    sanitized_url = _sanitize_url(url, sensitive_params)

    # Format the basic log message
    log_msg = LOG_REQUEST_COMPLETE.format(
        status_code=status_code,
        method=method,
        url=sanitized_url,
        duration=duration_ms,
        redirects=redirects,
    )
    formatted_msg = _format_log_message(request_id, log_msg)

    # Use appropriate log level based on status code
    if 200 <= status_code < 300:
        # Success responses
        logger.info(formatted_msg)
    elif 300 <= status_code < 400:
        # Redirection responses
        logger.info(formatted_msg)
    elif 400 <= status_code < 500:
        # Client error responses
        logger.warning(formatted_msg)
    else:
        # Server error responses or unknown status codes
        logger.error(formatted_msg)

    # Only log detailed information if DEBUG level is enabled
    if logger.isEnabledFor(logging.DEBUG):
        # Log response headers if provided
        if response_headers:
            masked_headers = _mask_sensitive_values(
                response_headers, sensitive_headers or DEFAULT_SENSITIVE_HEADERS
            )
            logger.debug(
                _format_log_message(request_id, f"Response headers: {masked_headers}")
            )

        # Log response body if provided
        if response_body:
            body_str = _truncate_body(response_body)
            logger.debug(_format_log_message(request_id, f"Response body: {body_str}"))


def log_request_error(
    request_id: str,
    url: str,
    error_type: str,
    error_msg: str,
    status_code: Optional[int] = None,
    response_body: Optional[str] = None,
    sensitive_params: Optional[Set[str]] = None,
) -> None:
    """Log an error during an HTTP request.

    Args:
        request_id: Unique request identifier
        url: Request URL
        error_type: Type of error
        error_msg: Error message
        status_code: Response status code if available
        response_body: Response body if available
        sensitive_params: Custom set of query params to mask in URLs
    """
    # Sanitize URL to mask sensitive query parameters
    sanitized_url = _sanitize_url(url, sensitive_params)

    # Format the basic error message
    base_msg = LOG_REQUEST_ERROR.format(error_type=error_type, url=sanitized_url)
    full_msg = f"{base_msg}: {error_msg}"

    if status_code:
        full_msg += f" (Status: {status_code})"

    # Choose log level based on status code if available
    if status_code and 400 <= status_code < 500:
        # Client errors are WARNING level
        logger.warning(_format_log_message(request_id, full_msg))
    else:
        # Server errors and network issues are ERROR level
        logger.error(_format_log_message(request_id, full_msg))

    # Log response body if available and debug logging is enabled
    if response_body and logger.isEnabledFor(logging.DEBUG):
        # Truncate if too long, using a shorter limit for error responses
        body_str = _truncate_body(response_body, MAX_ERROR_BODY_LENGTH)
        logger.debug(
            _format_log_message(request_id, f"Error response body: {body_str}")
        )


def log_middleware_event(
    request_id: str,
    middleware_name: str,
    event_type: str,
    detail: Any,
    sensitive_params: Optional[Set[str]] = None,
) -> None:
    """Log a middleware-related event.

    Args:
        request_id: Unique request identifier
        middleware_name: Name of the middleware
        event_type: Type of event
        detail: Event details
        sensitive_params: Custom set of query params to mask in URLs
    """
    # Handle URL sanitization if present in detail
    url = detail.get("url")
    if url and isinstance(url, str):
        sanitized_url = _sanitize_url(url, sensitive_params)
        # Create a new detail dict to avoid modifying the original
        if isinstance(detail, dict):
            detail = {**detail, "url": sanitized_url}

    # Format log message based on event type
    if event_type == "retry":
        # Retry attempts are WARNING level
        message = LOG_RETRY_ATTEMPT.format(
            attempt=detail.get("attempt"),
            max_retries=detail.get("max_retries"),
            url=detail.get("url", "(unknown URL)"),
        )
        logger.warning(_format_log_message(request_id, message))

    elif event_type == "cache_hit":
        # Cache hits are INFO level
        message = LOG_CACHE_HIT.format(url=detail.get("url", "(unknown URL)"))
        logger.info(_format_log_message(request_id, message))

    elif event_type == "cache_miss":
        # Cache misses are DEBUG level (high volume)
        if logger.isEnabledFor(logging.DEBUG):
            message = LOG_CACHE_MISS.format(url=detail.get("url", "(unknown URL)"))
            logger.debug(_format_log_message(request_id, message))

    elif event_type == "rate_limit":
        # Rate limiting that causes delay is INFO level (not an error, just expected behavior)
        message = LOG_RATE_LIMIT.format(
            url=detail.get("url", "(unknown URL)"), delay=detail.get("delay", 0)
        )
        # Include bucket info if available
        if "bucket" in detail:
            message += f" [bucket: {detail['bucket']}]"
        logger.info(_format_log_message(request_id, message))

    elif event_type == "circuit_breaker":
        # Circuit breaker state changes are WARNING level
        message = LOG_CIRCUIT_BREAKER.format(
            state=detail.get("state", "").upper(),
            host=detail.get("host", "unknown"),
        )
        logger.warning(_format_log_message(request_id, message))

    elif event_type == "error":
        # Middleware errors are ERROR level
        message = LOG_MIDDLEWARE_ERROR.format(middleware=middleware_name, error=detail)
        logger.error(_format_log_message(request_id, message))

    else:
        # All other middleware events are DEBUG level
        if logger.isEnabledFor(logging.DEBUG):
            message = f"{middleware_name}: {event_type} - {detail}"
            logger.debug(_format_log_message(request_id, message))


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


def log_redirect(
    request_id: str,
    status_code: int,
    next_url: str,
    sensitive_params: Optional[Set[str]] = None,
):
    """Log a redirect event.

    Args:
        request_id: Unique request identifier
        status_code: HTTP status code causing the redirect
        next_url: URL being redirected to
        sensitive_params: Custom set of query params to mask in URLs
    """
    if not logger.isEnabledFor(logging.DEBUG):
        return

    # Sanitize the redirect URL
    sanitized_url = _sanitize_url(next_url, sensitive_params)
    logger.debug(
        _format_log_message(
            request_id, f"Redirecting ({status_code}) to {sanitized_url}"
        )
    )


def log_http_response(
    context: RequestContext,
    response: Response,
    sensitive_params: Optional[Set[str]] = None,
):
    """Log the final HTTP response details.

    Args:
        context: Request context
        response: HTTP response
        sensitive_params: Custom set of query params to mask in URLs
    """
    if context.error:
        # If an error occurred *after* getting a response (e.g., 4xx/5xx handled by ErrorHandler),
        # the error logging takes precedence.
        return

    # Sanitize URL for logging
    request_url = str(response.request.url)
    sanitized_url = _sanitize_url(request_url, sensitive_params)

    # Format redirect info if applicable
    redirect_info = ""
    if context.metrics.redirect_count > 0:
        redirect_info = f" after {context.metrics.redirect_count} redirects"

    # Log at appropriate level based on status code
    status_code = response.status_code
    log_message = f"Response: {status_code} {response.request.method} {sanitized_url}{redirect_info}"

    # Use the same log level strategy as log_request_complete
    if 200 <= status_code < 300:
        # Success responses
        logger.info(_format_log_message(context.request_id, log_message))
    elif 300 <= status_code < 400:
        # Redirection responses
        logger.info(_format_log_message(context.request_id, log_message))
    elif 400 <= status_code < 500:
        # Client error responses
        logger.warning(_format_log_message(context.request_id, log_message))
    else:
        # Server error responses or unknown status codes
        logger.error(_format_log_message(context.request_id, log_message))


def log_http_error(
    context: RequestContext,
    error: HTTPError,
    error_type_name: str,
    sensitive_params: Optional[Set[str]] = None,
):
    """Log an HTTPError that occurred during the request or response handling.

    Args:
        context: Request context
        error: HTTP error
        error_type_name: Name of the error type
        sensitive_params: Custom set of query params to mask in URLs
    """
    # Get URL from context or use a default
    url = context.request.url_str if context.request else "(unknown URL)"
    sanitized_url = _sanitize_url(url, sensitive_params)

    # Format basic error message
    base_message = f"{error_type_name} for {sanitized_url}: {error.message}"
    if error.status_code is not None:
        base_message = f"{error_type_name} {error.status_code} for {sanitized_url}: {error.message}"

    # Log at appropriate level based on error type
    if isinstance(error, RequestTimeoutError):
        # Timeout errors are WARNING level
        logger.warning(
            _format_log_message(context.request_id, f"Timeout error: {base_message}")
        )
    elif isinstance(error, NetworkError):
        # Network errors are ERROR level
        logger.error(
            _format_log_message(context.request_id, f"Network error: {base_message}")
        )
    elif error.status_code is not None:
        # Determine log level based on status code
        level = logging.WARNING if 400 <= error.status_code < 500 else logging.ERROR
        logger.log(
            level,
            _format_log_message(context.request_id, f"HTTP error: {base_message}"),
        )
    else:
        # General HTTPError or other unexpected errors are ERROR level
        logger.error(_format_log_message(context.request_id, f"Error: {base_message}"))


def log_internal_error(
    request_id: str,
    request: Request,
    e: Exception,
    sensitive_params: Optional[Set[str]] = None,
) -> None:
    """Log unexpected internal errors during request execution.

    Args:
        request_id: Unique request identifier
        request: The original HTTP request object
        e: The exception that was raised
        sensitive_params: Custom set of query params to mask in URLs
    """
    # Internal errors are always ERROR level
    logger.error(
        _format_log_message(
            request_id, f"Unexpected internal error during request execution: {str(e)}"
        )
    )

    # Log detailed request information if DEBUG level is enabled
    if logger.isEnabledFor(logging.DEBUG):
        # Get URL and sanitize it
        url_str = str(request.url)
        sanitized_url = _sanitize_url(url_str, sensitive_params)

        # Prepare request details with masked sensitive information
        request_details = {
            "method": request.method,
            "url": sanitized_url,
            "headers": _mask_sensitive_values(
                request.headers, DEFAULT_SENSITIVE_HEADERS
            ),
        }

        # Log request details as JSON
        logger.debug(
            _format_log_message(
                request_id,
                f"Request details: {json.dumps(request_details, default=str)}",
            )
        )
