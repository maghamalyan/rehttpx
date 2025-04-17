"""Tests for the RetryAfterHeaderParser."""

from typing import Optional

import pytest
from datetime import datetime, timedelta, timezone

from rehttpx.retry.header_parser import RetryAfterHeaderParser


@pytest.fixture
def header_parser():
    return RetryAfterHeaderParser()


@pytest.mark.parametrize(
    "header_value, expected_delay",
    [
        ("60", 60.0),
        ("0", 0.0),
        ("120.5", 120.5),  # Test float parsing
        (None, None),
        ("", None),
        ("-10", None),  # Invalid negative delay
        ("abc", None),  # Invalid format
    ],
)
def test_parse_retry_after_seconds(
    header_parser: RetryAfterHeaderParser,
    header_value: str,
    expected_delay: Optional[float],
):
    """Test parsing Retry-After header with seconds format."""
    assert header_parser.parse(header_value) == expected_delay


def test_parse_retry_after_http_date_format(header_parser: RetryAfterHeaderParser):
    """Test parsing Retry-After header with HTTP date format."""
    # Create a future date string (e.g., 1 minute from now)
    future_time = datetime.now(timezone.utc) + timedelta(minutes=1)
    # Format according to RFC 1123 (preferred HTTP date format)
    date_str = future_time.strftime("%a, %d %b %Y %H:%M:%S GMT")

    delay = header_parser.parse(date_str)
    assert delay is not None
    assert 59.0 < delay <= 60.0  # Check within a small tolerance


def test_parse_retry_after_invalid_date_format(header_parser: RetryAfterHeaderParser):
    """Test parsing Retry-After header with invalid date format."""
    invalid_date_str = "Invalid Date String"
    assert header_parser.parse(invalid_date_str) is None


def test_parse_retry_after_past_date(header_parser: RetryAfterHeaderParser):
    """Test parsing Retry-After header with a date in the past."""
    # Create a past date string
    past_time = datetime.now(timezone.utc) - timedelta(minutes=1)
    date_str = past_time.strftime("%a, %d %b %Y %H:%M:%S GMT")
    assert header_parser.parse(date_str) is None


def test_parse_retry_after_timezone_handling(header_parser: RetryAfterHeaderParser):
    """Test timezone handling for HTTP dates."""
    # Generate future time in UTC
    future_time_utc = datetime.now(timezone.utc) + timedelta(minutes=1)
    # Format without explicit timezone specifier (parser should assume UTC)
    date_str_no_tz = future_time_utc.strftime("%a, %d %b %Y %H:%M:%S")  # No GMT

    delay = header_parser.parse(date_str_no_tz)
    assert delay is not None
    assert 59.0 < delay <= 60.0

    # Note: parsedate_to_datetime might not handle all timezone abbreviations correctly.
    # RFC 7231 prefers GMT. For this test, let's stick to GMT.
    future_time_gmt = datetime.now(timezone.utc) + timedelta(minutes=1)
    date_str_gmt = future_time_gmt.strftime("%a, %d %b %Y %H:%M:%S GMT")
    delay_gmt = header_parser.parse(date_str_gmt)
    assert delay_gmt is not None
    assert 59.0 < delay_gmt <= 60.0
