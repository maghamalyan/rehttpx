import logging
import uuid
from typing import Any, Optional, Set

from rehttpx.logging import logger, _format_log_message
from rehttpx.client.logging import _sanitize_url

LOG_RETRY_ATTEMPT = "Retry {attempt}/{max_retries}: {url}"
LOG_CACHE_HIT = "Cache hit: {url}"
LOG_CACHE_MISS = "Cache miss: {url}"
LOG_RATE_LIMIT = "Rate limited: {url} (delay={delay:.2f}ms)"
LOG_MIDDLEWARE_ERROR = "Middleware error in {middleware}: {error}"


def log_middleware_event(
    request_id: uuid.UUID,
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

    elif event_type == "error":
        # Middleware errors are ERROR level
        message = LOG_MIDDLEWARE_ERROR.format(middleware=middleware_name, error=detail)
        logger.error(_format_log_message(request_id, message))

    else:
        # All other middleware events are DEBUG level
        if logger.isEnabledFor(logging.DEBUG):
            message = f"{middleware_name}: {event_type} - {detail}"
            logger.debug(_format_log_message(request_id, message))
