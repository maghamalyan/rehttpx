import logging
from typing import Optional, Set, Dict
from urllib.parse import urlparse, parse_qs, urlencode, urlunparse

from .response import Response
from rehttpx.logging import (
    logger,
    _format_log_message,
    _mask_sensitive_values,
    DEFAULT_SENSITIVE_HEADERS,
    DEFAULT_SENSITIVE_PARAMS,
)
from ..models import RequestMetrics

MAX_ERROR_BODY_LENGTH = 500


def log_http_response(
    request_id: str,
    error: Optional[Exception],
    metrics: RequestMetrics,
    response: Response,
    sensitive_params: Optional[Set[str]] = None,
):
    """Log the final HTTP response details.

    Args:
        request_id: Request ID
        error: Optional error that occurred during the request
        metrics: Request metrics
        response: HTTP response
        sensitive_params: Custom set of query params to mask in URLs
    """
    if error:
        # If an error occurred *after* getting a response (e.g., 4xx/5xx handled by ErrorHandler),
        # the error logging takes precedence.
        return

    # Sanitize URL for logging
    request_url = str(response.request.url)
    sanitized_url = _sanitize_url(request_url, sensitive_params)

    # Format redirect info if applicable
    redirect_info = ""
    if metrics.redirect_count > 0:
        redirect_info = f" after {metrics.redirect_count} redirects"

    # Log at appropriate level based on status code
    status_code = response.status_code
    log_message = f"Response: {status_code} {response.request.method} {sanitized_url}{redirect_info}"

    # Use the same log level strategy as log_request_complete
    if 200 <= status_code < 300:
        # Success responses
        logger.info(_format_log_message(request_id, log_message))
    elif 300 <= status_code < 400:
        # Redirection responses
        logger.info(_format_log_message(request_id, log_message))
    elif 400 <= status_code < 500:
        # Client error responses
        logger.warning(_format_log_message(request_id, log_message))
    else:
        # Server error responses or unknown status codes
        logger.error(_format_log_message(request_id, log_message))


LOG_REQUEST_ERROR = "HTTP Error: {error_type} {url}"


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


LOG_REQUEST_COMPLETE = (
    "HTTP Response: {status_code} {method} {url} ({duration:.2f}ms){redirects}"
)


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


MAX_BODY_LENGTH = 1000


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
