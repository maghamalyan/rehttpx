import pytest
import math
import asyncio
import random
from collections import defaultdict
from unittest.mock import patch

from rehttpx.metrics.collector import MetricsCollector, MetricKeys


@pytest.fixture
async def collector():
    """
    Provides a fresh MetricsCollector instance with proper cleanup.

    This fixture is designed as an async fixture to ensure proper teardown
    and to match the asynchronous usage pattern of the collector.
    """
    collector = MetricsCollector()
    try:
        yield collector
    finally:
        # Reset the collector to clean state for the next test
        await collector.reset()


@pytest.mark.asyncio
async def test_init_state(collector):
    """Test initial state of the collector."""
    summary = await collector.get_summary()
    assert summary["total_requests"] == 0
    assert summary["successful_requests"] == 0
    assert summary["success_rate"] == 0.0
    assert summary["status_codes"] == {}
    assert summary["errors"] == {}
    assert summary["durations"] == {}

    # Check all standard metrics are initialized with zero values
    middleware_metrics = summary["middleware"]
    assert middleware_metrics[MetricKeys.CACHE_HITS] == 0
    assert middleware_metrics[MetricKeys.CACHE_MISSES] == 0
    assert middleware_metrics[MetricKeys.CACHE_STORES] == 0
    assert middleware_metrics[MetricKeys.CACHE_ERRORS] == 0
    assert middleware_metrics[MetricKeys.CIRCUIT_OPENED] == 0
    assert middleware_metrics[MetricKeys.CIRCUIT_FAILURES] == 0
    assert middleware_metrics[MetricKeys.RATE_LIMITED] == 0
    assert middleware_metrics[MetricKeys.RETRY_ATTEMPTS] == 0


@pytest.mark.asyncio
async def test_record_request_success(collector):
    """Test recording a successful request."""
    await collector.record_request(status_code=200, duration_ms=50.0)
    summary = await collector.get_summary()
    assert summary["total_requests"] == 1
    assert summary["successful_requests"] == 1
    assert summary["success_rate"] == 1.0
    assert summary["status_codes"] == {200: 1}
    assert summary["errors"] == {}
    assert summary["durations"] == {"min_ms": 50.0, "max_ms": 50.0, "avg_ms": 50.0}


@pytest.mark.asyncio
async def test_record_request_client_error(collector):
    """Test recording a client error request."""
    await collector.record_request(
        status_code=404, duration_ms=30.0, error="NotFoundError"
    )
    summary = await collector.get_summary()
    assert summary["total_requests"] == 1
    assert summary["successful_requests"] == 0
    assert summary["success_rate"] == 0.0
    assert summary["status_codes"] == {404: 1}
    assert summary["errors"] == {"NotFoundError": 1}
    assert summary["durations"] == {"min_ms": 30.0, "max_ms": 30.0, "avg_ms": 30.0}


@pytest.mark.asyncio
async def test_record_request_server_error(collector):
    """Test recording a server error request."""
    await collector.record_request(
        status_code=500, duration_ms=120.0, error="InternalServerError"
    )
    summary = await collector.get_summary()
    assert summary["total_requests"] == 1
    assert summary["successful_requests"] == 0
    assert summary["success_rate"] == 0.0
    assert summary["status_codes"] == {500: 1}
    assert summary["errors"] == {"InternalServerError": 1}
    assert summary["durations"] == {"min_ms": 120.0, "max_ms": 120.0, "avg_ms": 120.0}


@pytest.mark.asyncio
async def test_record_request_no_status_error(collector):
    """Test recording a request error without a status code."""
    await collector.record_request(
        status_code=None, duration_ms=10.0, error="ConnectTimeoutError"
    )
    summary = await collector.get_summary()
    assert summary["total_requests"] == 1
    assert summary["successful_requests"] == 0
    assert summary["success_rate"] == 0.0
    assert summary["status_codes"] == {}  # No status code recorded
    assert summary["errors"] == {"ConnectTimeoutError": 1}
    assert summary["durations"] == {"min_ms": 10.0, "max_ms": 10.0, "avg_ms": 10.0}


@pytest.mark.asyncio
async def test_record_middleware_metric(collector):
    """Test recording middleware metrics."""
    await collector.record_middleware_metric(MetricKeys.RETRY_ATTEMPTS, value=2)
    await collector.record_middleware_metric(MetricKeys.CACHE_HITS)
    await collector.record_middleware_metric(MetricKeys.CACHE_HITS)
    await collector.record_middleware_metric("new_metric", value=5)

    summary = await collector.get_summary()
    middleware_metrics = summary["middleware"]

    assert middleware_metrics[MetricKeys.CACHE_HITS] == 2
    assert middleware_metrics[MetricKeys.RETRY_ATTEMPTS] == 2
    assert middleware_metrics["new_metric"] == 5

    # Other metrics should remain at zero
    assert middleware_metrics[MetricKeys.CACHE_MISSES] == 0
    assert middleware_metrics[MetricKeys.CACHE_STORES] == 0
    assert middleware_metrics[MetricKeys.CACHE_ERRORS] == 0
    assert middleware_metrics[MetricKeys.CIRCUIT_OPENED] == 0
    assert middleware_metrics[MetricKeys.CIRCUIT_FAILURES] == 0
    assert middleware_metrics[MetricKeys.RATE_LIMITED] == 0


@pytest.mark.asyncio
async def test_get_summary_calculations(collector):
    """Test summary calculations with multiple requests."""
    # Mock time to have measurable differences
    with (
        patch("time.time") as mock_time,
        patch.object(collector, "_collection_start_time", 1000.0),
    ):
        # Start at a fixed time
        current_time = 1000.0
        mock_time.return_value = current_time

        # Record requests with time increments
        await collector.record_request(status_code=200, duration_ms=50)
        current_time += 1
        mock_time.return_value = current_time

        await collector.record_request(status_code=201, duration_ms=70)
        current_time += 1
        mock_time.return_value = current_time

        await collector.record_request(
            status_code=404, duration_ms=30, error="NotFound"
        )
        current_time += 1
        mock_time.return_value = current_time

        await collector.record_request(
            status_code=503, duration_ms=150, error="Unavailable"
        )
        current_time += 1
        mock_time.return_value = current_time

        await collector.record_request(status_code=200, duration_ms=60)
        current_time += 1
        mock_time.return_value = current_time

        summary = await collector.get_summary()

        # Totals
        assert summary["total_requests"] == 5
        assert summary["successful_requests"] == 3
        assert math.isclose(summary["success_rate"], 0.6)

        # Statuses
        assert summary["status_codes"] == {200: 2, 201: 1, 404: 1, 503: 1}

        # Errors
        assert summary["errors"] == {"NotFound": 1, "Unavailable": 1}

        # Durations
        assert summary["durations"]["min_ms"] == 30
        assert summary["durations"]["max_ms"] == 150
        expected_avg = (50 + 70 + 30 + 150 + 60) / 5
        assert math.isclose(summary["durations"]["avg_ms"], expected_avg)

        # Check requests per second and errors per second
        # The time span should start from collection creation, not first request
        time_span = summary["time_span_seconds"]
        expected_time_span = 5.0  # We advanced time 5 seconds from start
        assert time_span == expected_time_span, (
            f"Time span should be {expected_time_span}"
        )

        # Verify rates
        assert summary["requests_per_second"] == pytest.approx(5 / time_span, abs=0.01)
        assert summary["errors_per_second"] == pytest.approx(2 / time_span, abs=0.01)


@pytest.mark.asyncio
async def test_reset(collector):
    """Test resetting the collector."""
    # Mock time to have measurable differences
    with (
        patch("time.time") as mock_time,
        patch.object(collector, "_collection_start_time", 1000.0),
    ):
        # Start at a fixed time
        current_time = 1000.0
        mock_time.return_value = current_time

        # Record some data
        await collector.record_request(status_code=200, duration_ms=50)
        await collector.record_middleware_metric(MetricKeys.CACHE_HITS)

        # Advance time to create a measurable time span
        current_time += 5.0
        mock_time.return_value = current_time

        # Check state before reset
        summary_before = await collector.get_summary()
        assert summary_before["total_requests"] == 1
        assert summary_before["middleware"][MetricKeys.CACHE_HITS] == 1
        assert summary_before["time_span_seconds"] == 5.0, (
            "Time span should be exactly 5.0 seconds"
        )

        # Reset - this should update _collection_start_time to current_time
        await collector.reset()

        # Advance time after reset
        current_time += 2.0
        mock_time.return_value = current_time

        # Check state after reset
        summary_after = await collector.get_summary()
        assert summary_after["total_requests"] == 0
        assert summary_after["successful_requests"] == 0
        assert summary_after["success_rate"] == 0.0
        assert summary_after["status_codes"] == {}
        assert summary_after["errors"] == {}
        assert summary_after["durations"] == {}

        # Check all middleware metrics are reset
        middleware_metrics = summary_after["middleware"]
        assert middleware_metrics[MetricKeys.CACHE_HITS] == 0
        assert middleware_metrics[MetricKeys.CACHE_MISSES] == 0
        assert middleware_metrics[MetricKeys.CACHE_STORES] == 0
        assert middleware_metrics[MetricKeys.CACHE_ERRORS] == 0
        assert middleware_metrics[MetricKeys.CIRCUIT_OPENED] == 0
        assert middleware_metrics[MetricKeys.CIRCUIT_FAILURES] == 0
        assert middleware_metrics[MetricKeys.RATE_LIMITED] == 0
        assert middleware_metrics[MetricKeys.RETRY_ATTEMPTS] == 0

        # Check that time span is measured from time of reset to current time
        assert summary_after["time_span_seconds"] == 2.0, (
            "Time span after reset should be exactly 2.0 seconds"
        )


@pytest.mark.asyncio
async def test_no_deadlock_reset_and_record(collector):
    """Test that we don't get deadlocks between reset and other operations."""

    # First operation: start a reset but don't complete it yet
    reset_task = asyncio.create_task(collector.reset())

    # Allow the reset task to start but not complete
    await asyncio.sleep(0.01)

    # Second operation: record a request (this would deadlock before our fix)
    record_task = asyncio.create_task(
        collector.record_request(status_code=200, duration_ms=100)
    )

    # Use a timeout to detect potential deadlocks
    done, pending = await asyncio.wait([reset_task, record_task], timeout=1.0)

    # Assert that both tasks completed (no deadlock)
    assert len(done) == 2, "Deadlock detected: not all tasks completed"
    assert len(pending) == 0, "Some tasks are still pending"

    # Verify both operations happened
    summary = await collector.get_summary()
    assert summary["total_requests"] == 1
    assert summary["status_codes"] == {200: 1}


@pytest.mark.asyncio
async def test_concurrent_record_request(collector):
    """Test concurrent calls to record_request and record_middleware_metric."""
    num_tasks = 50  # Number of concurrent requests to simulate
    status_codes = [200, 201, 404, 500, 503, None]  # Possible outcomes
    errors = [None, None, "NotFound", "ServerError", "Timeout", "ConnectError"]
    middleware_metrics = [
        MetricKeys.RETRY_ATTEMPTS,
        MetricKeys.CACHE_HITS,
        MetricKeys.CACHE_MISSES,
        MetricKeys.CACHE_STORES,
        MetricKeys.CACHE_ERRORS,
        MetricKeys.RATE_LIMITED,
        MetricKeys.CIRCUIT_OPENED,
        MetricKeys.CIRCUIT_FAILURES,
    ]

    tasks = []
    expected_total_requests = num_tasks
    expected_successful_requests = 0
    expected_status_counts = defaultdict(int)
    expected_error_counts = defaultdict(int)
    expected_durations = []
    expected_middleware_counts = {k: 0 for k in collector._middleware_counters}

    async def worker(i):
        # Vary data for each task
        status = random.choice(status_codes)
        error = errors[status_codes.index(status)]  # Simple mapping for this test
        duration = random.uniform(10.0, 200.0)
        middleware_action = random.choice(
            middleware_metrics + [None]
        )  # Sometimes record middleware

        # Record expected values for verification
        nonlocal expected_successful_requests
        if status is not None:
            expected_status_counts[status] += 1
            if 200 <= status < 300:
                expected_successful_requests += 1
        if error:
            expected_error_counts[error] += 1
        expected_durations.append(duration)
        if middleware_action:
            expected_middleware_counts[middleware_action] += 1

        # Perform the actual recording concurrently
        await collector.record_request(
            status_code=status, duration_ms=duration, error=error
        )
        if middleware_action:
            await collector.record_middleware_metric(middleware_action)

    for i in range(num_tasks):
        tasks.append(asyncio.create_task(worker(i)))

    # Run all tasks concurrently
    await asyncio.gather(*tasks)

    # Verify the final summary
    summary = await collector.get_summary()

    assert summary["total_requests"] == expected_total_requests
    assert summary["successful_requests"] == expected_successful_requests
    assert summary["status_codes"] == dict(expected_status_counts)
    assert summary["errors"] == dict(expected_error_counts)
    assert summary["middleware"] == expected_middleware_counts

    # Duration checks
    assert len(collector._request_durations) == expected_total_requests
    if expected_durations:
        assert math.isclose(summary["durations"]["min_ms"], min(expected_durations))
        assert math.isclose(summary["durations"]["max_ms"], max(expected_durations))
        assert math.isclose(
            summary["durations"]["avg_ms"],
            sum(expected_durations) / len(expected_durations),
        )


@pytest.mark.asyncio
async def test_recent_metrics_window(collector):
    """Test the time-windowed metrics retrieval functionality."""
    # Record some requests with timestamps spread over time
    # We need to manipulate time to simulate passage of time without actually waiting

    # Use shorter window for testing
    window_seconds = 10

    # Patch both the metrics collector's _collection_start_time and time.time
    with (
        patch("time.time") as mock_time,
        patch.object(collector, "_collection_start_time", 1000.0),
    ):
        # Start at a fixed time
        current_time = 1000.0
        mock_time.return_value = current_time

        # Record a request at the start time (should be outside the window later)
        await collector.record_request(status_code=200, duration_ms=50)

        # Move forward 5 seconds (should be within window)
        current_time += 5
        mock_time.return_value = current_time
        await collector.record_request(
            status_code=400, duration_ms=75, error="ClientError"
        )

        # Move forward 4 more seconds (should be within window)
        current_time += 4
        mock_time.return_value = current_time
        await collector.record_request(
            status_code=500, duration_ms=100, error="ServerError"
        )

        # Record middleware metric
        await collector.record_middleware_metric(MetricKeys.CACHE_HITS)

        # Move forward 2 more seconds (this is now the current time)
        current_time += 2
        mock_time.return_value = current_time

        # Get recent metrics for a 10-second window
        # This should include the second and third requests but not the first
        recent = await collector.get_recent_metrics(window_seconds=window_seconds)

        # Verify window parameters
        assert recent["window_seconds"] == window_seconds
        assert recent["window_start_time"] == current_time - window_seconds
        assert recent["window_end_time"] == current_time

        # Verify counts (should only include events within the window)
        assert recent["total_requests"] == 2  # Only the requests within the window
        assert recent["successful_requests"] == 0  # None were 2xx status
        assert recent["status_codes"] == {400: 1, 500: 1}
        assert recent["errors"] == {"ClientError": 1, "ServerError": 1}

        # Check middleware metrics
        assert recent["middleware"][MetricKeys.CACHE_HITS] == 1

        # Check rate calculations
        assert recent["requests_per_second"] == pytest.approx(
            0.2, abs=0.01
        )  # 2 requests / 10 seconds

        # Verify time-series data is included
        assert "time_series" in recent
        assert "requests" in recent["time_series"]
        assert "status_codes" in recent["time_series"]
        assert "errors" in recent["time_series"]
        assert "middleware" in recent["time_series"]


@pytest.mark.asyncio
async def test_get_trends(collector):
    """Test the trends analysis functionality across multiple time windows."""
    # Create data across different time periods
    with (
        patch("time.time") as mock_time,
        patch.object(collector, "_collection_start_time", 1000.0),
    ):
        # Start at a fixed time
        current_time = 1000.0
        mock_time.return_value = current_time

        # Record initial requests
        for _ in range(10):
            await collector.record_request(status_code=200, duration_ms=50)

        # Move forward 30 seconds (within 1-minute window)
        current_time += 30
        mock_time.return_value = current_time

        # Record more requests with different characteristics
        for _ in range(5):
            await collector.record_request(
                status_code=500, duration_ms=100, error="ServerError"
            )

        # Move forward another 40 seconds (outside 1-minute window but within 5-minute window)
        current_time += 40
        mock_time.return_value = current_time

        # Record more requests
        for _ in range(20):
            await collector.record_request(status_code=200, duration_ms=75)

        # Get trends for 30s, 1m, and 5m windows
        window_sizes = [30, 60, 300]
        trends = await collector.get_trends(window_sizes=window_sizes)

        # Verify structure
        assert "windows" in trends
        assert "all_time" in trends
        assert "trends" in trends

        # Check window data
        for size in window_sizes:
            assert str(size) in trends["windows"]

        # 30s window should only have the most recent 20 requests (all successful)
        assert trends["windows"]["30"]["total_requests"] == 20
        assert trends["windows"]["30"]["success_rate"] == 1.0

        # 60s window should have the middle 5 requests (all errors) + the recent 20 (25 total)
        assert trends["windows"]["60"]["total_requests"] == 25
        assert trends["windows"]["60"]["success_rate"] == 0.8  # 20/25

        # 300s window should have all 35 requests
        assert trends["windows"]["300"]["total_requests"] == 35
        assert (
            pytest.approx(trends["windows"]["300"]["success_rate"], abs=0.001) == 0.857
        )  # 30/35, rounded

        # Check all-time stats
        assert trends["all_time"]["total_requests"] == 35

        # Check trend calculations between windows
        assert "30_to_60" in trends["trends"]
        assert "60_to_300" in trends["trends"]

        # Success rate should decrease from 30s to 60s (100% → 80%)
        assert trends["trends"]["30_to_60"]["success_rate_change_pct"] < 0
