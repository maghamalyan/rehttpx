"""Define and expose shared instruments for *rehttpx*.

Importing this module implicitly calls :pyfunc:`rehttpx.telemetry.configure`
so that a global MeterProvider is ready before we create instruments.
"""

from typing import Mapping

from opentelemetry import metrics

from .config import configure

configure()  # safe no-op if already configured elsewhere

meter = metrics.get_meter("rehttpx", "1.0.0")

# Instruments ---------------------------------------------------------------
# Names are stable; do **not** rename once published – dashboards depend on them.


class _HistogramWrapper:
    """Thin wrapper to expose ``record`` and ``set`` for histograms."""

    def __init__(self, hist):
        self._hist = hist

    def record(self, value: float | int, attrs: Mapping[str, str] | None = None):
        self._hist.record(value, attributes=attrs or {})

    # Alias for code that previously expected a gauge-like ``set``
    def set(self, value: float | int, attrs: Mapping[str, str] | None = None):  # noqa: D401
        self.record(value, attrs)


def _make_counter(name: str, description: str, unit: str = "1"):
    return meter.create_counter(name=name, description=description, unit=unit)


# Factory returning Histogram wrapper
def _make_hist(name: str, description: str, unit: str = "1") -> _HistogramWrapper:
    return _HistogramWrapper(
        meter.create_histogram(name=name, description=description, unit=unit)
    )


request_counter = meter.create_counter(
    name="rehttpx.request.total",
    unit="1",
    description="Total HTTP requests sent",
)

request_duration_hist = meter.create_histogram(
    name="rehttpx.request.duration_ms",
    unit="ms",
    description="Request latency",
)

# --- cache -----------------------------------------------------------------
cache_hit_counter = _make_counter("rehttpx.cache.hit", "Cache hit occurrences")
cache_miss_counter = _make_counter("rehttpx.cache.miss", "Cache miss occurrences")
cache_bypass_counter = _make_counter("rehttpx.cache.bypass", "Cache bypass occurrences")
cache_revalidation_counter = _make_counter(
    "rehttpx.cache.revalidation", "Cache revalidation events"
)
cache_error_counter = _make_counter("rehttpx.cache.error", "Cache error occurrences")
cache_store_counter = _make_counter("rehttpx.cache.store", "Cache store operations")

cache_response_size_hist = _make_hist(
    "rehttpx.cache.response_size", "Cached response size", unit="bytes"
)
cache_ttl_hist = _make_hist("rehttpx.cache.ttl", "Cache TTL", unit="s")

cache_compression_ratio_hist = _make_hist(
    "rehttpx.cache.compression_ratio", "Compression ratio", unit="ratio"
)
cache_compression_bytes_saved_hist = _make_hist(
    "rehttpx.cache.compression_bytes_saved", "Bytes saved by compression", unit="bytes"
)

# --- rate limit -------------------------------------------------------------
rate_limit_requests_counter = _make_counter(
    "rehttpx.rate_limit.request", "Requests seen by rate limiter"
)
rate_limit_limited_counter = _make_counter(
    "rehttpx.rate_limit.limited", "Requests limited by rate limiter"
)
rate_limit_wait_time_hist = _make_hist(
    "rehttpx.rate_limit.wait_time_ms", "Delay introduced by rate limiter", unit="ms"
)

# --- retry ------------------------------------------------------------------
retry_attempts_counter = _make_counter("rehttpx.retry.attempt", "Retry attempts")
retry_success_counter = _make_counter("rehttpx.retry.success", "Successful retries")
retry_failure_counter = _make_counter("rehttpx.retry.failure", "Retry failures")
retry_wait_time_hist = _make_hist(
    "rehttpx.retry.wait_time_ms", "Wait time between retries", unit="ms"
)
retry_error_counter = _make_counter("rehttpx.retry.error", "Retry errors by type")

# ---------------------------------------------------------------------------
# Aliases (legacy gauge-style names used by middleware refactor) -------------
#
# These keep the middleware patches minimal while we gradually clean up API.
cache_response_size_gauge = cache_response_size_hist
cache_ttl_gauge = cache_ttl_hist
cache_compression_ratio_gauge = cache_compression_ratio_hist
cache_compression_bytes_saved_gauge = cache_compression_bytes_saved_hist

# Export symbols that will be re-exported by telemetry.__init__
__all__ = [
    "meter",
    "request_counter",
    "request_duration_hist",
    # cache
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
    # rate limit
    "rate_limit_requests_counter",
    "rate_limit_limited_counter",
    "rate_limit_wait_time_hist",
    # retry
    "retry_attempts_counter",
    "retry_success_counter",
    "retry_failure_counter",
    "retry_wait_time_hist",
    "retry_error_counter",
]
