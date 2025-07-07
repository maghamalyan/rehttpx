"""
Module for parsing HTTP Retry-After headers.
"""

import datetime
from datetime import timezone
from email.utils import parsedate_to_datetime
from typing import Optional
from rehttpx.logging import get_logger


logger = get_logger(__name__)


class RetryAfterHeaderParser:
    """
    Parses the Retry-After HTTP header value.

    Supports both delay-seconds (integer) and HTTP-date formats.
    See RFC 6585 Section 4 and RFC 7231 Section 7.1.3.
    """

    def parse(self, header_value: str | None) -> Optional[float]:
        """
        Parses the Retry-After header value.

        Args:
            response: The response containing the Retry-After header.

        Returns:
            The retry delay in seconds if parsing is successful and the time is in the future,
            otherwise None. Returns None if the header is invalid or represents a past date.
        """
        if not header_value:
            return None

        try:
            # Try parsing as an integer (delay-seconds)
            delay_seconds = float(header_value)
            if delay_seconds < 0:
                logger.warning(
                    "Invalid Retry-After header (negative delay)",
                    extra={
                        "event": "retry_after_invalid_negative",
                        "header_value": header_value,
                    },
                )
                return None
            logger.debug(
                "Parsed Retry-After delay-seconds",
                extra={
                    "event": "retry_after_seconds",
                    "delay_seconds": delay_seconds,
                },
            )
            return delay_seconds
        except ValueError:
            # If not an integer, try parsing as an HTTP-date
            pass

        try:
            # Attempt to parse as an HTTP-date
            retry_after_dt = parsedate_to_datetime(header_value)

            # Ensure it's timezone-aware (parsedate_to_datetime handles common formats)
            if retry_after_dt.tzinfo is None:
                # RFC 7231 states that recipients of a timestamp without a timezone
                # MUST interpret it as GMT (UTC). parsedate_to_datetime usually handles this,
                # but we ensure it here for robustness.
                retry_after_dt = retry_after_dt.replace(tzinfo=timezone.utc)

            # Calculate the delay from now (UTC)
            now_utc = datetime.datetime.now(timezone.utc)
            delay_timedelta = retry_after_dt - now_utc

            if delay_timedelta.total_seconds() <= 0:
                # Date is in the past, do not retry based on this header
                logger.debug(
                    "Retry-After date in the past",
                    extra={
                        "event": "retry_after_past",
                        "header_value": header_value,
                        "parsed_date": retry_after_dt.isoformat(),
                    },
                )
                return None

            delay_seconds = delay_timedelta.total_seconds()
            logger.debug(
                "Parsed Retry-After HTTP-date",
                extra={
                    "event": "retry_after_date",
                    "header_value": header_value,
                    "delay_seconds": delay_seconds,
                },
            )
            return delay_seconds

        except (TypeError, ValueError) as e:
            # ValueError can be raised by parsedate_to_datetime for invalid formats
            # TypeError can occur if the input is fundamentally wrong
            logger.warning(
                "Failed to parse Retry-After header",
                extra={
                    "event": "retry_after_parse_error",
                    "header_value": header_value,
                    "error": str(e),
                },
            )
            return None
