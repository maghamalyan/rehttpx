import pytest
import time
import asyncio
from unittest.mock import MagicMock

# Import necessary classes
from rehttpx.middleware.metrics import MetricsMiddleware
from rehttpx.config import MetricsConfig, ClientConfig
from rehttpx.metrics import MetricsCollector, MetricKeys
from rehttpx.client import Response, Request
from rehttpx.middleware import RequestContext


# --- Fixtures ---


@pytest.fixture
def metrics_config():
    return MetricsConfig()


@pytest.fixture
def client_config():
    return ClientConfig(base_url="http://test.example.com")


@pytest.fixture
def metrics_collector():
    # Use the real collector for all tests
    return MetricsCollector()


@pytest.fixture
def metrics_middleware(metrics_config, metrics_collector):
    return MetricsMiddleware(config=metrics_config, metrics_collector=metrics_collector)


@pytest.fixture
def real_context(client_config):
    """Create a real RequestContext with appropriate attributes for testing."""
    request = Request(method="GET", url="http://test.example.com/api/test")
    context = RequestContext(
        request=request,
        config=client_config,
        metrics_collector=None,  # This will be set by the middleware
    )
    context.start_time = time.monotonic()
    return context


@pytest.fixture
def mock_response(real_context):
    """Return a real Response object for testing."""
    return Response(status_code=200, content=b"OK", request=real_context.request)


# --- Test Cases ---


@pytest.mark.asyncio
async def test_process_request_sets_collector(
    metrics_middleware, real_context, metrics_collector
):
    """Test that process_request sets the metrics collector on the context."""
    # Arrange
    # Ensure the context doesn't have the collector set initially (as per real_context fixture)
    assert real_context.metrics_collector is None

    # Act
    result = await metrics_middleware.process_request(real_context)

    # Assert
    assert result.metrics_collector is metrics_collector


@pytest.mark.asyncio
async def test_direct_metrics_access(metrics_config):
    """Test that direct access to metrics collector works and doesn't deadlock."""
    # Create a real collector instead of a mock for this test
    collector = MetricsCollector()
    middleware = MetricsMiddleware(config=metrics_config, metrics_collector=collector)

    # Create a mock context
    context = MagicMock(spec=RequestContext)
    context.start_time = time.monotonic() - 1.0  # 1 second ago
    context.metrics = MagicMock()
    context.metrics.total_duration_ms = None
    context.response = MagicMock()
    context.response.status_code = 200
    context.error = None

    # Process the request first
    await middleware.process_request(context)

    # Then process the response
    await middleware.process_response(context)

    # Verify metrics were recorded correctly
    summary = await collector.get_summary()
    assert summary["total_requests"] == 1
    assert summary["successful_requests"] == 1
    assert summary["status_codes"] == {200: 1}


@pytest.mark.asyncio
async def test_middleware_no_nested_locks(metrics_config):
    """Test that our middleware implementation doesn't cause deadlocks."""
    # Create a real collector
    collector = MetricsCollector()
    middleware = MetricsMiddleware(config=metrics_config, metrics_collector=collector)

    # Create a context with a response
    context = MagicMock(spec=RequestContext)
    context.start_time = time.monotonic() - 0.5
    context.metrics = MagicMock()
    context.metrics.total_duration_ms = None
    context.response = MagicMock()
    context.response.status_code = 200
    context.error = None

    # Create concurrent tasks that would previously cause deadlocks
    tasks = []
    for _ in range(10):
        tasks.append(asyncio.create_task(middleware.process_response(context)))

    # Use a timeout to detect potential deadlocks
    done, pending = await asyncio.wait(tasks, timeout=1.0)

    # Assert no deadlocks
    assert len(done) == 10, "Deadlock detected: not all tasks completed"
    assert len(pending) == 0, "Some tasks are still pending"

    # Verify all metrics were recorded
    summary = await collector.get_summary()
    assert summary["total_requests"] == 10


# --- New comprehensive test cases for metrics middleware ---


@pytest.mark.asyncio
async def test_metrics_enabled_disabled_toggle(
    metrics_config, real_context, mock_response
):
    """Test that metrics can be dynamically enabled and disabled."""
    # Create a fresh collector for this test
    collector = MetricsCollector()

    # Create middleware initially enabled
    metrics_config.enabled = True
    middleware = MetricsMiddleware(config=metrics_config, metrics_collector=collector)

    # Process first request (enabled)
    real_context.response = mock_response
    await middleware.process_request(real_context)
    await middleware.process_response(real_context)

    # Verify metrics were recorded
    summary1 = await collector.get_summary()
    assert summary1["total_requests"] == 1

    # Disable metrics and process second request
    middleware.enabled = False
    await middleware.process_request(real_context)
    await middleware.process_response(real_context)

    # Verify no additional metrics were recorded
    summary2 = await collector.get_summary()
    assert summary2["total_requests"] == 1  # Still 1, not 2

    # Re-enable metrics and process third request
    middleware.enabled = True
    await middleware.process_request(real_context)
    await middleware.process_response(real_context)

    # Verify metrics are now being recorded again
    summary3 = await collector.get_summary()
    assert summary3["total_requests"] == 2  # Now incremented to 2


@pytest.mark.asyncio
async def test_metrics_precise_timing(real_context, mock_response):
    """Test precise timing metrics calculation with high precision."""
    # Create real components for this test
    collector = MetricsCollector()
    config = MetricsConfig(enabled=True)
    middleware = MetricsMiddleware(config=config, metrics_collector=collector)

    # Process the request
    await middleware.process_request(real_context)

    # Sleep a precise amount of time to simulate processing
    await asyncio.sleep(0.01)  # 10ms

    # Add response and process it
    real_context.response = mock_response
    await middleware.process_response(real_context)

    # Verify timing is accurate
    summary = await collector.get_summary()

    # Check duration is in expected range (at least 10ms)
    assert summary["durations"]["min_ms"] >= 10, "Duration should be at least 10ms"
    # But not unreasonably high (gives some buffer for test execution)
    assert summary["durations"]["min_ms"] < 100, "Duration should be less than 100ms"


@pytest.mark.asyncio
async def test_metrics_counter_accuracy(metrics_config, real_context):
    """Test that counter metrics are accurate across multiple request cycles."""
    # Create fresh collector
    collector = MetricsCollector()
    middleware = MetricsMiddleware(config=metrics_config, metrics_collector=collector)

    # Simulate multiple requests with different status codes
    status_codes = [200, 200, 404, 500, 200, 403]

    # Process multiple requests
    for status_code in status_codes:
        # Reset context for new request
        real_context.response = None
        real_context.error = None

        # Process request
        await middleware.process_request(real_context)

        # Simulate response
        mock_resp = MagicMock(spec=Response)
        mock_resp.status_code = status_code
        real_context.response = mock_resp

        # Process response
        await middleware.process_response(real_context)

    # Verify metrics were recorded accurately
    summary = await collector.get_summary()

    # Check total requests
    assert summary["total_requests"] == len(status_codes)

    # Check status code counts
    assert summary["status_codes"][200] == 3
    assert summary["status_codes"][404] == 1
    assert summary["status_codes"][500] == 1
    assert summary["status_codes"][403] == 1

    # Check success count (200 status codes)
    assert summary["successful_requests"] == 3


@pytest.mark.asyncio
async def test_metrics_context_population(metrics_config, real_context):
    """Test that the metrics context is properly populated during request processing."""
    # Create real components
    collector = MetricsCollector()
    middleware = MetricsMiddleware(config=metrics_config, metrics_collector=collector)

    # Process request (should populate metrics)
    await middleware.process_request(real_context)

    # Now context should have metrics collector
    assert real_context.metrics_collector is collector

    # Record middleware events to test context synchronization
    await collector.record_middleware_metric(MetricKeys.RETRY_ATTEMPTS, 2)
    await collector.record_middleware_metric(MetricKeys.CACHE_HITS)
    await collector.record_middleware_metric(MetricKeys.CIRCUIT_OPENED)

    # Add response to process
    mock_resp = MagicMock(spec=Response)
    mock_resp.status_code = 200
    real_context.response = mock_resp

    # Process response (should sync metrics to context)
    await middleware.process_response(real_context)

    # Verify context metrics were populated correctly
    assert real_context.metrics.retry_attempts == 2
    assert real_context.metrics.was_cached is True
    assert real_context.metrics.circuit_breaker_opened is True
    assert real_context.metrics.total_duration_ms > 0


@pytest.mark.asyncio
async def test_metrics_middleware_concurrency(metrics_config):
    """Test that the metrics middleware handles concurrent requests correctly."""
    # Create real components
    collector = MetricsCollector()
    middleware = MetricsMiddleware(config=metrics_config, metrics_collector=collector)

    # Number of concurrent requests to simulate
    concurrency = 100

    # Create a function to process a complete request
    async def process_complete_request(status_code):
        # Create a fresh context for each request to avoid interference
        context = MagicMock(spec=RequestContext)
        context.start_time = time.monotonic()
        context.metrics = MagicMock()
        context.metrics.total_duration_ms = None
        context.error = None  # Add this to avoid AttributeError

        # Process the request stage
        await middleware.process_request(context)

        # Add a small random delay to simulate processing
        await asyncio.sleep(0.001)

        # Add response with given status code
        context.response = MagicMock(spec=Response)
        context.response.status_code = status_code

        # Process the response stage
        await middleware.process_response(context)

        return context

    # Create a mix of successful and error responses
    status_codes = [200] * 70 + [404] * 15 + [500] * 15

    # Create and gather concurrent tasks
    tasks = [
        process_complete_request(status_codes[i % len(status_codes)])
        for i in range(concurrency)
    ]

    # Execute all tasks concurrently
    contexts = await asyncio.gather(*tasks)

    # Verify all contexts have duration set
    for context in contexts:
        assert context.metrics.total_duration_ms is not None

    # Verify metrics were recorded correctly
    summary = await collector.get_summary()

    # Check total count
    assert summary["total_requests"] == concurrency

    # Check status code distribution
    expected_200s = (concurrency // len(status_codes)) * 70
    expected_404s = (concurrency // len(status_codes)) * 15
    expected_500s = (concurrency // len(status_codes)) * 15

    # Allow small variation due to the modulo operation in the loop
    assert abs(summary["status_codes"].get(200, 0) - expected_200s) <= 5
    assert abs(summary["status_codes"].get(404, 0) - expected_404s) <= 5
    assert abs(summary["status_codes"].get(500, 0) - expected_500s) <= 5


@pytest.mark.asyncio
async def test_metrics_middleware_integration(metrics_config, client_config):
    """
    Integration test to verify metrics middleware works properly with real request flow.
    This simulates the entire request-response cycle with various middleware events.
    """
    # Create real components
    collector = MetricsCollector()
    middleware = MetricsMiddleware(config=metrics_config, metrics_collector=collector)

    # Create a complete request/response flow with various events
    async def simulate_complete_flow(
        with_error=False, with_cache=False, with_retry=False
    ):
        # Create a fresh context
        request = Request(method="GET", url="http://test.example.com/api/test")
        context = RequestContext(request=request, config=client_config)
        context.start_time = time.monotonic()

        # Process the request (start of pipeline)
        context = await middleware.process_request(context)

        # Simulate middleware events
        if with_retry:
            await collector.record_middleware_metric(MetricKeys.RETRY_ATTEMPTS, 2)

        if with_cache:
            await collector.record_middleware_metric(MetricKeys.CACHE_HITS)

        # Small delay to simulate processing
        await asyncio.sleep(0.005)

        if with_error:
            # Simulate an error
            context.error = ValueError("Test integration error")
            await middleware.process_exception(context)
        else:
            # Simulate successful response
            context.response = Response(
                status_code=200 if not with_retry else 429,
                content=b"Integration Success",
                request=context.request,
            )
            await middleware.process_response(context)

        return context

    # Reset collector
    await collector.reset()

    # Process multiple requests with different scenarios
    context1 = await simulate_complete_flow()  # Normal success
    context2 = await simulate_complete_flow(with_error=True)  # With error
    context3 = await simulate_complete_flow(with_cache=True)  # With cache hit
    context4 = await simulate_complete_flow(with_retry=True)  # With retries

    # Verify individual contexts have correct metrics
    assert context1.metrics.total_duration_ms > 0
    assert context1.metrics.was_cached is False
    assert context1.metrics.retry_attempts == 0

    assert context2.metrics.total_duration_ms > 0

    assert context3.metrics.was_cached is True

    assert context4.metrics.retry_attempts == 2

    # Verify collector has aggregate metrics
    summary = await collector.get_summary()
    assert summary["total_requests"] == 4
    assert summary["successful_requests"] == 2  # context1 and context3
    assert summary["errors"].get("ValueError", 0) == 1
    assert summary["middleware"][MetricKeys.RETRY_ATTEMPTS] == 2
    assert summary["middleware"][MetricKeys.CACHE_HITS] == 1


@pytest.mark.asyncio
async def test_metrics_middleware_error_tracking(metrics_config, real_context):
    """Test that error metrics are properly tracked and categorized."""
    # Create real components
    collector = MetricsCollector()
    middleware = MetricsMiddleware(config=metrics_config, metrics_collector=collector)

    # Reset collector
    await collector.reset()

    # Process multiple requests with different error types
    error_types = [
        ValueError("Value error"),
        TypeError("Type error"),
        ConnectionError("Connection error"),
        ValueError("Another value error"),  # Duplicate to test counting
    ]

    for error in error_types:
        # Reset context for new request
        real_context.error = None
        real_context.response = None

        # Process request
        await middleware.process_request(real_context)

        # Set error and process exception
        real_context.error = error
        await middleware.process_exception(real_context)

    # Verify error metrics
    summary = await collector.get_summary()

    # Check error counts
    assert summary["errors"]["ValueError"] == 2
    assert summary["errors"]["TypeError"] == 1
    assert summary["errors"]["ConnectionError"] == 1

    # Check total requests
    assert summary["total_requests"] == len(error_types)

    # Check timing
    assert len(summary["durations"]) > 0
