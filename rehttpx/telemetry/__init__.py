"""Public interface for OpenTelemetry metrics integration.

This package is internal to *rehttpx* but intentionally lightweight so that
library users can import helper instruments directly if they wish::

    from rehttpx.telemetry import request_counter
    request_counter.add(1, {"method": "GET"})

Typical users will not call :pyfunc:`configure` themselves – the first import of
``rehttpx.telemetry`` configures a global OTel ``MeterProvider`` with a default
OTLP exporter.  If an application wants Prometheus or a bespoke exporter, call
``configure()`` *before* the first HTTP request or simply import this package.
"""

from __future__ import annotations

from .config import configure  # noqa: F401 – re-export
from .metrics import (  # noqa: F401 – re-export helpers
    meter,
    request_counter,
    request_duration_hist,
    # cache
    cache_hit_counter,
    cache_miss_counter,
    cache_bypass_counter,
    cache_revalidation_counter,
    cache_error_counter,
    cache_store_counter,
    cache_response_size_gauge,
    cache_ttl_gauge,
    cache_compression_ratio_gauge,
    cache_compression_bytes_saved_gauge,
    # rate limit
    rate_limit_requests_counter,
    rate_limit_limited_counter,
    rate_limit_wait_time_hist,
    # retry
    retry_attempts_counter,
    retry_success_counter,
    retry_failure_counter,
    retry_wait_time_hist,
    retry_error_counter,
)
from .middleware import record_latency

__all__ = [
    "configure",
    "meter",
    "request_counter",
    "request_duration_hist",
    "cache_hit_counter",
    "cache_miss_counter",
    "cache_bypass_counter",
    "cache_revalidation_counter",
    "cache_error_counter",
    "cache_store_counter",
    "cache_response_size_gauge",
    "cache_ttl_gauge",
    "cache_compression_ratio_gauge",
    "cache_compression_bytes_saved_gauge",
    "rate_limit_requests_counter",
    "rate_limit_limited_counter",
    "rate_limit_wait_time_hist",
    "retry_attempts_counter",
    "retry_success_counter",
    "retry_failure_counter",
    "retry_wait_time_hist",
    "retry_error_counter",
    "record_latency",
]
