import asyncio
import logging
import time
from collections import defaultdict, deque
from typing import Any, DefaultDict, Dict, List, Optional, Deque, Tuple

logger = logging.getLogger("rehttpx")


# Standardized metric keys for middleware-specific metrics
# These constants should be used by all middleware when calling record_middleware_metric
class MetricKeys:
    # Retry middleware metrics
    RETRY_ATTEMPTS = "retry_attempts"

    # Cache middleware metrics
    CACHE_HITS = "cache_hits"
    CACHE_MISSES = "cache_misses"
    CACHE_STORES = "cache_stores"
    CACHE_ERRORS = "cache_errors"

    # Rate limit middleware metrics
    RATE_LIMITED = "rate_limited"

    # Circuit breaker middleware metrics
    CIRCUIT_OPENED = "circuit_opened"
    CIRCUIT_FAILURES = "circuit_breaker_failures"

    # Metrics for per-request tracking
    WAS_CACHED = "was_cached"
    WAS_RATE_LIMITED = "was_rate_limited"
    CIRCUIT_BREAKER_OPENED = "circuit_breaker_opened"
    REDIRECT_COUNT = "redirect_count"


class MetricsCollector:
    """
    Central aggregator for HTTP request metrics with time-based analysis capabilities.

    This class collects and aggregates metrics about HTTP requests, including
    status codes, response times, errors, and middleware-specific metrics.
    It provides thread-safe collection with asyncio locks and methods to
    retrieve aggregated statistics both for all-time and configurable time windows.

    The MetricsCollector is designed to be used by the HTTP client and its
    middleware components, and provides data to exporters for visualization
    or monitoring. It supports detailed analysis through time-windowed metrics
    and trend analysis.

    Metrics tracked:
    - Request counts (total and successful)
    - Status code distribution
    - Response time statistics (min, max, average)
    - Error type distribution
    - Middleware-specific metrics (retries, cache hits, etc.)
    - Time-based metrics for trend analysis
    - Rate metrics (requests per second, errors per second)

    Example:
        >>> collector = MetricsCollector()
        >>> await collector.record_request(200, 150.5)  # 200 OK, 150.5ms
        >>> await collector.record_middleware_metric("cache_hits")
        >>> summary = await collector.get_summary()
        >>> recent = await collector.get_recent_metrics(window_seconds=60)  # Last minute
    """

    def __init__(self, time_window_size: int = 300) -> None:
        """
        Initialize the metrics collector with empty metrics counters.

        Sets up internal data structures for tracking various metrics and
        initializes an asyncio lock for thread-safe operations. Also configures
        time-based metrics with a default window of 5 minutes (300 seconds).

        Args:
            time_window_size: Size of the time window for recent metrics in seconds
                              (default: 300 seconds / 5 minutes)
        """
        self._lock = asyncio.Lock()
        self._time_window_size = time_window_size
        self._collection_start_time = time.time()

        # Status code counters
        self._status_counters: DefaultDict[int, int] = defaultdict(int)

        # Timing metrics
        self._request_durations: List[float] = []

        # Error counters
        self._error_counters: DefaultDict[str, int] = defaultdict(int)

        # Middleware metrics - Global counters across all requests
        self._middleware_counters: Dict[str, int] = {
            MetricKeys.RETRY_ATTEMPTS: 0,
            MetricKeys.CACHE_HITS: 0,
            MetricKeys.CACHE_MISSES: 0,
            MetricKeys.CACHE_STORES: 0,
            MetricKeys.CACHE_ERRORS: 0,
            MetricKeys.RATE_LIMITED: 0,
            MetricKeys.CIRCUIT_OPENED: 0,
            MetricKeys.CIRCUIT_FAILURES: 0,
        }

        # Current request metrics - Used to sync back to request context
        self._current_request_metrics: Dict[str, Any] = {
            MetricKeys.RETRY_ATTEMPTS: 0,
            MetricKeys.REDIRECT_COUNT: 0,
            MetricKeys.WAS_CACHED: False,
            MetricKeys.WAS_RATE_LIMITED: False,
            MetricKeys.CIRCUIT_BREAKER_OPENED: False,
        }

        # Request counter
        self._total_requests: int = 0
        self._successful_requests: int = 0

        # Time-based metrics for trend analysis
        # Each entry is a tuple of (timestamp, metric_data)
        self._time_series: Dict[str, Deque[Tuple[float, Any]]] = {
            "requests": deque(maxlen=1000),  # Store up to 1000 data points
            "status_codes": deque(maxlen=1000),
            "durations": deque(maxlen=1000),
            "errors": deque(maxlen=1000),
            "middleware": deque(maxlen=1000),
        }

        # Last metric update timestamp
        self._last_update_time = time.time()

    async def record_request(
        self,
        status_code: Optional[int],
        duration_ms: float,
        error: Optional[str] = None,
    ) -> None:
        """
        Record metrics for a completed HTTP request.

        This method updates counters for total requests, status codes,
        successful requests, and error types. It also records the
        request duration for timing statistics and updates the time-series
        data for trend analysis.

        Args:
            status_code: HTTP status code (None if request failed before response)
            duration_ms: Request duration in milliseconds
            error: Optional error type name that occurred during the request
        """
        current_time = time.time()

        async with self._lock:
            self._total_requests += 1
            is_success = False

            # Record status code
            if status_code is not None:
                self._status_counters[status_code] += 1
                if 200 <= status_code < 300:
                    self._successful_requests += 1
                    is_success = True

            # Record duration
            self._request_durations.append(duration_ms)

            # Record error
            if error:
                self._error_counters[error] += 1

            # Record time-series data for trend analysis

            # Record request metrics (total and successful) over time
            self._time_series["requests"].append(
                (
                    current_time,
                    {"count": 1, "success": int(is_success), "timestamp": current_time},
                )
            )

            # Record status code distribution over time
            if status_code is not None:
                self._time_series["status_codes"].append(
                    (
                        current_time,
                        {"status_code": status_code, "timestamp": current_time},
                    )
                )

            # Record durations over time
            self._time_series["durations"].append(
                (current_time, {"duration_ms": duration_ms, "timestamp": current_time})
            )

            # Record errors over time
            if error:
                self._time_series["errors"].append(
                    (current_time, {"error_type": error, "timestamp": current_time})
                )

            # Update middleware metrics time-series with current snapshot
            self._time_series["middleware"].append(
                (
                    current_time,
                    {
                        "counters": dict(self._middleware_counters),
                        "timestamp": current_time,
                    },
                )
            )

            # Update the last update time
            self._last_update_time = current_time

    async def record_middleware_metric(self, name: str, value: int = 1) -> None:
        """
        Record a middleware-specific metric.

        This method increments a named counter for tracking middleware-specific
        events like retries, cache hits, rate limiting events, etc. It updates
        both the global counter and the current request metrics, and also records
        the event in the time-series data for trend analysis.

        Args:
            name: Metric name to increment (e.g., "retry_attempts", "cache_hits")
            value: Value to add (default is 1 for counter increment)
        """
        current_time = time.time()

        async with self._lock:
            # Update global counters
            if name in self._middleware_counters:
                self._middleware_counters[name] += value
            else:
                # Add new counter if needed
                self._middleware_counters[name] = value

            # Update per-request metrics based on the event type
            if name == MetricKeys.RETRY_ATTEMPTS:
                self._current_request_metrics[MetricKeys.RETRY_ATTEMPTS] += value
            elif name == MetricKeys.CACHE_HITS:
                self._current_request_metrics[MetricKeys.WAS_CACHED] = True
            elif name == MetricKeys.RATE_LIMITED:
                self._current_request_metrics[MetricKeys.WAS_RATE_LIMITED] = True
            elif name == MetricKeys.CIRCUIT_OPENED:
                self._current_request_metrics[MetricKeys.CIRCUIT_BREAKER_OPENED] = True

            # Record middleware event in time-series data
            self._time_series["middleware"].append(
                (
                    current_time,
                    {
                        "metric_name": name,
                        "value": value,
                        "counters": dict(self._middleware_counters),
                        "timestamp": current_time,
                    },
                )
            )

            # Update the last update time
            self._last_update_time = current_time

    async def get_summary(self) -> Dict[str, Any]:
        """
        Get a summary of all collected metrics since collector initialization.

        This method calculates aggregate statistics from the collected metrics
        and returns them in a structured dictionary. It includes request counts,
        success rates, status code distribution, error counts, timing statistics,
        and middleware metrics.

        Returns:
            Dictionary with aggregated metrics organized by category
        """
        async with self._lock:
            # Calculate stats for request durations
            duration_stats = {}
            if self._request_durations:
                duration_stats = {
                    "min_ms": min(self._request_durations),
                    "max_ms": max(self._request_durations),
                    "avg_ms": sum(self._request_durations)
                    / len(self._request_durations),
                }

            # Calculate success rate
            success_rate = 0.0
            if self._total_requests > 0:
                success_rate = self._successful_requests / self._total_requests

            # Calculate the total time range of collected metrics in seconds
            time_span = time.time() - self._collection_start_time

            # Calculate per-second rates based on the time span
            requests_per_second = self._total_requests / max(1, time_span)
            error_rate = sum(self._error_counters.values()) / max(1, time_span)

            return {
                "total_requests": self._total_requests,
                "successful_requests": self._successful_requests,
                "success_rate": success_rate,
                "requests_per_second": round(requests_per_second, 2),
                "errors_per_second": round(error_rate, 2),
                "time_span_seconds": round(time_span, 1),
                "status_codes": dict(self._status_counters),
                "errors": dict(self._error_counters),
                "durations": duration_stats,
                "middleware": dict(self._middleware_counters),
            }

    async def get_recent_metrics(
        self, window_seconds: Optional[int] = None
    ) -> Dict[str, Any]:
        """
        Get metrics for a recent time window.

        This method retrieves metrics for a specified time window, allowing for
        analysis of recent trends and performance. It supports flexible window sizes,
        defaulting to the time window size configured for the collector.

        Args:
            window_seconds: Size of the time window in seconds (None uses the collector's default)

        Returns:
            Dictionary with recent metrics organized by category, including rates and trends
        """
        # Use configured window size if none specified
        if window_seconds is None:
            window_seconds = self._time_window_size

        cutoff_time = time.time() - window_seconds

        async with self._lock:
            # Filter time-series data to the specified window
            recent_requests = [
                (t, d) for t, d in self._time_series["requests"] if t >= cutoff_time
            ]
            recent_status_codes = [
                (t, d) for t, d in self._time_series["status_codes"] if t >= cutoff_time
            ]
            recent_durations = [
                (t, d) for t, d in self._time_series["durations"] if t >= cutoff_time
            ]
            recent_errors = [
                (t, d) for t, d in self._time_series["errors"] if t >= cutoff_time
            ]
            recent_middleware = [
                (t, d) for t, d in self._time_series["middleware"] if t >= cutoff_time
            ]

            # Aggregate metrics for the window
            window_request_count = len(recent_requests)
            window_successful_requests = sum(
                1 for _, d in recent_requests if d["success"] == 1
            )

            # Calculate success rate for the window
            window_success_rate = 0.0
            if window_request_count > 0:
                window_success_rate = window_successful_requests / window_request_count

            # Calculate requests per second and errors per second for the window
            requests_per_second = window_request_count / max(1, window_seconds)
            error_count = len(recent_errors)
            errors_per_second = error_count / max(1, window_seconds)

            # Calculate duration statistics for the window
            window_durations = [d["duration_ms"] for _, d in recent_durations]
            window_duration_stats = {}
            if window_durations:
                window_duration_stats = {
                    "min_ms": min(window_durations),
                    "max_ms": max(window_durations),
                    "avg_ms": sum(window_durations) / len(window_durations),
                    "p95_ms": sorted(window_durations)[
                        int(len(window_durations) * 0.95)
                    ]
                    if len(window_durations) > 10
                    else None,
                    "count": len(window_durations),
                }

            # Aggregate status codes for the window
            window_status_codes: Dict[int, int] = {}
            for _, d in recent_status_codes:
                status = d["status_code"]
                window_status_codes[status] = window_status_codes.get(status, 0) + 1

            # Aggregate errors for the window
            window_errors: Dict[str, int] = {}
            for _, d in recent_errors:
                error_type = d["error_type"]
                window_errors[error_type] = window_errors.get(error_type, 0) + 1

            # Aggregate middleware metrics for the window
            window_middleware: Dict[str, str] = {}
            if recent_middleware:
                # Use the latest snapshot as it contains cumulative values
                latest_middleware = (
                    recent_middleware[-1][1]["counters"] if recent_middleware else {}
                )
                window_middleware = latest_middleware

            # Create result dictionary with additional metadata
            return {
                "window_seconds": window_seconds,
                "window_start_time": cutoff_time,
                "window_end_time": time.time(),
                "total_requests": window_request_count,
                "successful_requests": window_successful_requests,
                "success_rate": window_success_rate,
                "requests_per_second": round(requests_per_second, 2),
                "errors_per_second": round(errors_per_second, 2),
                "status_codes": window_status_codes,
                "errors": window_errors,
                "durations": window_duration_stats,
                "middleware": window_middleware,
                # Include raw time-series data for custom analysis if needed
                "time_series": {
                    "requests": recent_requests,
                    "status_codes": recent_status_codes,
                    "durations": recent_durations,
                    "errors": recent_errors,
                    "middleware": recent_middleware,
                },
            }

    async def reset(self) -> None:
        """
        Reset all metrics to their initial state.

        This method clears all counters and statistics, effectively
        resetting the collector to its initial state. This can be useful
        for periodic reporting or when changing monitoring contexts.

        After resetting, metrics collection will continue but all previous
        data is cleared, and the collection start time is reset to the current time.
        """
        async with self._lock:
            # Reset basic counters
            self._status_counters.clear()
            self._request_durations.clear()
            self._error_counters.clear()

            # Reset middleware counters
            for key in self._middleware_counters:
                self._middleware_counters[key] = 0

            # Reset request counters
            self._total_requests = 0
            self._successful_requests = 0

            # Reset current request metrics (avoid nested locks by updating directly)
            self._current_request_metrics = {
                MetricKeys.RETRY_ATTEMPTS: 0,
                MetricKeys.REDIRECT_COUNT: 0,
                MetricKeys.WAS_CACHED: False,
                MetricKeys.WAS_RATE_LIMITED: False,
                MetricKeys.CIRCUIT_BREAKER_OPENED: False,
            }

            # Clear time-series data
            for series in self._time_series.values():
                series.clear()

            # Reset collection start time
            self._collection_start_time = time.time()
            self._last_update_time = time.time()

    async def reset_current_request_metrics(self) -> None:
        """
        Reset metrics for the current request.

        This should be called at the start of a new request to clear
        any accumulated metrics from previous requests.
        """
        async with self._lock:
            self._current_request_metrics = {
                MetricKeys.RETRY_ATTEMPTS: 0,
                MetricKeys.REDIRECT_COUNT: 0,
                MetricKeys.WAS_CACHED: False,
                MetricKeys.WAS_RATE_LIMITED: False,
                MetricKeys.CIRCUIT_BREAKER_OPENED: False,
            }

    async def get_trends(
        self, window_sizes: List[int] = [60, 300, 900, 3600]
    ) -> Dict[str, Any]:
        """
        Get metrics for multiple time windows to analyze trends.

        This method retrieves metrics for multiple time windows (e.g., 1 minute,
        5 minutes, 15 minutes, 1 hour) to help analyze trends over time. It
        calculates key metrics for each window and returns them in a structured
        format for easy comparison.

        Args:
            window_sizes: List of time window sizes in seconds
                          Default: [60, 300, 900, 3600] (1min, 5min, 15min, 1hr)

        Returns:
            Dictionary with metrics for each window and rate-of-change analysis
        """
        result: Dict[str, Dict[Any, Any]] = {"windows": {}}

        # Get metrics for each window
        for window_size in window_sizes:
            window_metrics = await self.get_recent_metrics(window_size)

            # Store only the key metrics for trend analysis (not the full time series)
            result["windows"][str(window_size)] = {
                "window_seconds": window_size,
                "total_requests": window_metrics["total_requests"],
                "success_rate": window_metrics["success_rate"],
                "requests_per_second": window_metrics["requests_per_second"],
                "errors_per_second": window_metrics["errors_per_second"],
                "avg_duration_ms": window_metrics["durations"].get("avg_ms")
                if window_metrics["durations"]
                else None,
                "p95_duration_ms": window_metrics["durations"].get("p95_ms")
                if window_metrics["durations"]
                else None,
            }

        # Add overall stats
        overall = await self.get_summary()
        result["all_time"] = {
            "total_requests": overall["total_requests"],
            "success_rate": overall["success_rate"],
            "requests_per_second": overall["requests_per_second"],
            "errors_per_second": overall["errors_per_second"],
            "avg_duration_ms": overall["durations"].get("avg_ms")
            if overall["durations"]
            else None,
            "time_span_seconds": overall["time_span_seconds"],
        }

        # Calculate trends (changes between different windows)
        if len(window_sizes) > 1:
            result["trends"] = {}

            # Sort windows by size (smallest to largest)
            sorted_windows = sorted(window_sizes)

            # Calculate trends between adjacent windows
            for i in range(len(sorted_windows) - 1):
                smaller_window = str(sorted_windows[i])
                larger_window = str(sorted_windows[i + 1])

                smaller_metrics = result["windows"][smaller_window]
                larger_metrics = result["windows"][larger_window]

                # Calculate percentage changes
                trend_key = f"{smaller_window}_to_{larger_window}"
                result["trends"][trend_key] = {}

                # Only calculate trends if both windows have data
                if (
                    smaller_metrics["total_requests"] > 0
                    and larger_metrics["total_requests"] > 0
                ):
                    # Success rate trend
                    if smaller_metrics["success_rate"] > 0:
                        success_rate_change = (
                            (
                                larger_metrics["success_rate"]
                                - smaller_metrics["success_rate"]
                            )
                            / smaller_metrics["success_rate"]
                        ) * 100
                        result["trends"][trend_key]["success_rate_change_pct"] = round(
                            success_rate_change, 1
                        )

                    # Requests per second trend
                    if smaller_metrics["requests_per_second"] > 0:
                        rps_change = (
                            (
                                larger_metrics["requests_per_second"]
                                - smaller_metrics["requests_per_second"]
                            )
                            / smaller_metrics["requests_per_second"]
                        ) * 100
                        result["trends"][trend_key][
                            "requests_per_second_change_pct"
                        ] = round(rps_change, 1)

                    # Duration trend
                    if (
                        smaller_metrics["avg_duration_ms"] is not None
                        and larger_metrics["avg_duration_ms"] is not None
                        and smaller_metrics["avg_duration_ms"] > 0
                    ):
                        duration_change = (
                            (
                                larger_metrics["avg_duration_ms"]
                                - smaller_metrics["avg_duration_ms"]
                            )
                            / smaller_metrics["avg_duration_ms"]
                        ) * 100
                        result["trends"][trend_key]["avg_duration_change_pct"] = round(
                            duration_change, 1
                        )

        return result
