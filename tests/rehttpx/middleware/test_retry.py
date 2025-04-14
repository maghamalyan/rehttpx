import pytest
import time
import email.utils
from datetime import datetime, timedelta
from unittest.mock import AsyncMock, MagicMock, patch
import logging  # Import logging

# Import necessary classes
from rehttpx.middleware.retry import RetryMiddleware
from rehttpx.config import RetryConfig, ClientConfig, TimeoutConfig
from rehttpx.client import Response, Request
from rehttpx.models import RequestMetrics
from rehttpx.middleware import RequestContext
from rehttpx.errors import (
    HTTPError,
    RequestTimeoutError,
    RetryLimitExceeded,
    SimpleResponse,
    HttpConnectionError,  # Import HttpConnectionError
    SimpleRequest,
)
from rehttpx.metrics import MetricsCollector, MetricKeys
from pydantic import HttpUrl


# Configure logging level for tests
@pytest.fixture(autouse=True)
def setup_logging():
    logger = logging.getLogger("rehttpx")
    # If handlers are already present, clear them to avoid duplicate output
    # This might be needed if tests run multiple times or in complex setups
    if logger.hasHandlers():
        logger.handlers.clear()

    # Add a handler if none exists (or after clearing)
    handler = logging.StreamHandler()
    formatter = logging.Formatter(
        "%(asctime)s - %(name)s - %(levelname)s - %(message)s"
    )
    handler.setFormatter(formatter)
    logger.addHandler(handler)
    logger.setLevel(logging.DEBUG)
    # Ensure pytest captures the logs
    logger.propagate = True


# --- Fixtures ---


@pytest.fixture
def retry_config():
    # Use real config but add RequestTimeoutError to retryable exceptions for tests
    return RetryConfig(
        retry_exceptions=[RequestTimeoutError, HttpConnectionError],
        backoff_factor=0.5,  # Set specific backoff for tests expecting it
    )


@pytest.fixture
def retry_middleware(retry_config):
    return RetryMiddleware(config=retry_config)  # Use real middleware


@pytest.fixture
def mock_request(method="GET"):
    # Need to ensure this matches the real Request object structure
    req = MagicMock(spec=Request)
    req.method = method
    req.url_str = "http://test.com/path"
    req.headers = {}
    req.url = MagicMock()
    req.url.host = "test.com"
    req.config = {}
    return req


@pytest.fixture
def mock_response(status_code=500, headers=None):
    # Need to ensure this matches the real Response object structure
    resp = MagicMock(spec=Response)
    resp.status_code = status_code
    resp.headers = headers or {}
    return resp


@pytest.fixture
def metrics_collector():
    return MetricsCollector()


@pytest.fixture
def client_config():
    return ClientConfig(timeout=10.0, base_url="http://test.com")


@pytest.fixture
def mock_context(
    mock_request, metrics_collector, client_config, mock_response=None, error=None
):
    # Need to ensure this matches the real RequestContext structure
    ctx = MagicMock(spec=RequestContext)
    ctx.request = mock_request
    ctx.response = mock_response
    ctx.error = error
    ctx.metrics = MagicMock(spec=RequestMetrics)  # Mock Metrics object
    ctx.metrics.retry_attempts = 0  # Initialize retry count
    ctx.request_id = "retry-test-id"
    ctx.start_time = time.monotonic()  # Use real time
    ctx.metrics_collector = metrics_collector
    ctx.config = client_config
    return ctx


# --- Test Cases: Helper Methods --- #


@pytest.mark.parametrize(
    "error, method, expected",
    [
        (
            HTTPError(
                message="Server Error",
                response=SimpleResponse(status_code=500),
                request=SimpleRequest(method="GET", url=HttpUrl("http://test.com")),
            ),
            "GET",
            True,
        ),
        (
            HTTPError(
                message="Server Error",
                response=SimpleResponse(status_code=503),
                request=SimpleRequest(method="POST", url=HttpUrl("http://test.com")),
            ),
            "POST",
            False,
        ),
        (
            HTTPError(
                message="Client Error",
                response=SimpleResponse(status_code=400),
                request=SimpleRequest(method="GET", url=HttpUrl("http://test.com")),
            ),
            "GET",
            False,
        ),
        (RequestTimeoutError("Timeout"), "GET", True),  # Retryable exception
        (
            HttpConnectionError("Connection failed"),
            "GET",
            True,
        ),  # Use HttpConnectionError
        (ValueError(), "GET", False),  # Non-retryable exception
        (
            HTTPError(
                message="Server Error",
                request=SimpleRequest(method="DELETE", url=HttpUrl("http://test.com")),
            ),
            "DELETE",
            False,
        ),
        (None, "GET", False),  # No error
    ],
)
def test_is_retryable(
    retry_middleware, mock_request, retry_config, error, method, expected
):
    """Test _is_retryable logic with various error types and methods."""
    # Arrange
    mock_request.method = method
    # Create a minimal context, we only need request and error for this test
    context = MagicMock(spec=RequestContext)
    context.request = mock_request
    context.error = error
    context.request_id = "test-is-retryable"

    # Act - use the real _is_retryable method
    result = retry_middleware._is_retryable(context)

    # Assert
    assert result == expected


@pytest.mark.parametrize(
    "headers, respect_header, expected_time",
    [
        ({"Retry-After": "10"}, True, 10.0),  # Integer seconds
        ({"Retry-After": "5.5"}, True, 5.5),  # Float seconds
        ({}, True, None),  # No header
        ({"Retry-After": "10"}, False, None),  # Header ignored
        ({"Retry-After": ""}, True, None),  # Empty header value
        ({"Retry-After": "-10"}, True, 0),  # Negative value (should be clamped to 0)
        (
            {"Retry-After": "100000"},
            True,
            86400,
        ),  # Very large value (should be capped at 24h)
    ],
)
def test_get_retry_after_seconds(
    retry_middleware, mock_context, headers, respect_header, expected_time
):
    """Test _get_retry_after logic with seconds format."""
    # Arrange
    retry_middleware.respect_retry_after = respect_header
    mock_response = MagicMock(spec=Response)
    mock_response.headers = headers
    mock_context.response = mock_response

    # Act
    result = retry_middleware._get_retry_after(mock_context)

    # Assert
    assert result == expected_time


def test_get_retry_after_http_date_format(retry_middleware, mock_context):
    """Test _get_retry_after logic with HTTP date format."""
    # Arrange
    retry_middleware.respect_retry_after = True

    # Create a timestamp 30 seconds in the future
    future_time = datetime.now() + timedelta(seconds=30)
    http_date = email.utils.formatdate(
        time.mktime(future_time.timetuple()), localtime=False, usegmt=True
    )

    mock_response = MagicMock(spec=Response)
    mock_response.headers = {"Retry-After": http_date}
    mock_context.response = mock_response

    # Act
    result = retry_middleware._get_retry_after(mock_context)

    # Assert
    assert result is not None
    # Allow a small tolerance for test execution time
    assert 25 <= result <= 35, f"Expected ~30s, got {result}s"


def test_get_retry_after_invalid_format(retry_middleware, mock_context):
    """Test _get_retry_after logic with invalid format."""
    # Arrange
    retry_middleware.respect_retry_after = True
    mock_response = MagicMock(spec=Response)
    mock_response.headers = {"Retry-After": "invalid-format"}
    mock_context.response = mock_response

    # Act
    result = retry_middleware._get_retry_after(mock_context)

    # Assert
    assert result is None


def test_get_retry_after_past_date(retry_middleware, mock_context):
    """Test _get_retry_after logic with a date in the past."""
    # Arrange
    retry_middleware.respect_retry_after = True

    # Create a timestamp 30 seconds in the past
    past_time = datetime.now() - timedelta(seconds=30)
    http_date = email.utils.formatdate(
        time.mktime(past_time.timetuple()), localtime=False, usegmt=True
    )

    mock_response = MagicMock(spec=Response)
    mock_response.headers = {"Retry-After": http_date}
    mock_context.response = mock_response

    # Act
    result = retry_middleware._get_retry_after(mock_context)

    # Assert
    assert result == 0, "Retry-After in the past should return 0"


@patch("random.uniform")
@pytest.mark.parametrize(
    "retry_count, retry_after, expected_base_backoff",
    [
        (1, None, 0.5),  # 0.5 * (2^0)
        (2, None, 1.0),  # 0.5 * (2^1)
        (3, None, 2.0),  # 0.5 * (2^2)
        (1, 5.0, 5.0),  # retry_after overrides calculation
    ],
)
def test_calculate_backoff(
    mock_uniform, retry_middleware, retry_count, retry_after, expected_base_backoff
):
    """Test _calculate_backoff logic including jitter."""
    # Arrange
    mock_expected_jitter = 0.01  # Arbitrary small jitter value for testing
    mock_uniform.return_value = mock_expected_jitter

    # Act
    backoff = retry_middleware._calculate_backoff(retry_count, retry_after)

    # Assert
    if retry_after is not None:
        # If Retry-After is provided, it should be used directly (no backoff/jitter)
        assert backoff == pytest.approx(retry_after)
        mock_uniform.assert_not_called()  # Ensure uniform wasn't called when retry_after is present
    else:
        # Calculate expected backoff without jitter
        base_wait = retry_middleware.backoff_factor * (2 ** (retry_count - 1))
        # Expected backoff is base + mocked jitter value
        expected_backoff = base_wait + mock_expected_jitter
        # Clamp backoff if max_backoff is defined (though not in default config)
        expected_backoff = min(expected_backoff, retry_middleware.max_backoff)

        assert backoff == pytest.approx(expected_backoff)
        # Check that random.uniform was called correctly
        expected_jitter_range = base_wait * retry_middleware.jitter_ratio
        mock_uniform.assert_called_once_with(0, expected_jitter_range)


# --- Test Cases: process_exception --- #


@pytest.mark.asyncio
async def test_process_exception_max_retries_reached(
    retry_middleware, mock_request, retry_config
):
    """Test process_exception raises RetryLimitExceeded when max retries is reached."""
    # Arrange
    retryable_error = HTTPError(
        message="Server Error", response=SimpleResponse(status_code=500)
    )
    context = RequestContext(
        request=mock_request,
        config=retry_config,
        error=retryable_error,
        metrics=RequestMetrics(),  # Initialize metrics
        start_time=time.monotonic(),
        request_id="test",
    )
    context.metrics.retry_attempts = retry_config.max_retries  # Set attempts on metrics

    # We need to set the request method for _is_retryable check
    mock_request.method = "GET"  # A retryable method

    # Patch _is_retryable to return True for this test
    with patch.object(retry_middleware, "_is_retryable", return_value=True):
        # Act & Assert
        with pytest.raises(RetryLimitExceeded) as exc_info:
            await retry_middleware.process_exception(context)

        # Assert the original error is preserved
        assert exc_info.value.__cause__ is retryable_error


@pytest.mark.asyncio
async def test_process_exception_non_retryable(
    retry_middleware, mock_request, retry_config
):
    """Test process_exception returns context immediately for non-retryable errors/methods."""
    # Arrange
    # Use a retryable error status but a non-retryable method
    retryable_error = HTTPError(
        message="Server Error", response=SimpleResponse(status_code=500)
    )
    mock_request.method = "POST"  # POST is typically not in default retry_methods

    context = RequestContext(
        request=mock_request,
        config=retry_config,
        error=retryable_error,
        metrics=RequestMetrics(),
        start_time=time.monotonic(),
        request_id="test-non-retry",
    )
    initial_retry_attempts = context.metrics.retry_attempts

    # Act
    result_context = await retry_middleware.process_exception(context)

    # Assert
    assert result_context is context  # Should return the same context object
    assert (
        result_context.metrics.retry_attempts == initial_retry_attempts
    )  # Retry count should not increment
    assert result_context.error is retryable_error  # Error should remain unchanged


@pytest.mark.asyncio
@patch("asyncio.sleep", return_value=None)  # Mock sleep
@patch.object(
    RetryMiddleware, "_calculate_backoff", return_value=0.5
)  # Mock backoff calculation
async def test_process_exception_triggers_retry(
    mock_calculate_backoff, mock_sleep, retry_middleware, mock_request, retry_config
):
    """Test process_exception triggers retry logic for a retryable error."""
    # Arrange
    retryable_error = HTTPError(
        message="Server Error", response=SimpleResponse(status_code=500)
    )
    mock_request.method = "GET"  # Retryable method

    context = RequestContext(
        request=mock_request,
        config=retry_config,
        error=retryable_error,
        metrics=RequestMetrics(),
        start_time=time.monotonic(),
        request_id="test-triggers-retry",
    )
    metrics_collector = AsyncMock(spec=MetricsCollector)
    context.metrics_collector = metrics_collector

    # Patch is_retryable to return True for this test
    with patch.object(retry_middleware, "_is_retryable", return_value=True):
        # Act
        result_context = await retry_middleware.process_exception(context)

        # Assert
        assert result_context is context  # Should modify context in-place

        # Verify metrics collector was called
        metrics_collector.record_middleware_metric.assert_called_once_with(
            MetricKeys.RETRY_ATTEMPTS
        )

        # Check sleep was called
        assert mock_sleep.called

        assert result_context.error is None  # Error should be cleared
        assert result_context.response is None  # Response should be cleared


@pytest.mark.asyncio
@patch("asyncio.sleep", return_value=None)  # Mock sleep
async def test_process_exception_triggers_retry_with_retry_after(
    mock_sleep, retry_middleware, mock_request, retry_config
):
    """Test process_exception uses Retry-After header for delay when present."""
    # Arrange
    # Simulate an error that includes Retry-After (e.g., 429)
    retryable_error = HTTPError(
        message="Too Many Requests",
        response=SimpleResponse(status_code=429, headers={"Retry-After": "10"}),
    )
    mock_request.method = "GET"  # Retryable method

    context = RequestContext(
        request=mock_request,
        config=retry_config,  # Assumes respect_retry_after_header=True
        error=retryable_error,
        metrics=RequestMetrics(),
        start_time=time.monotonic(),
        request_id="test-retry-after",
    )
    metrics_collector = AsyncMock(spec=MetricsCollector)
    context.metrics_collector = metrics_collector

    # Patch is_retryable to return True for this test
    with patch.object(retry_middleware, "_is_retryable", return_value=True):
        # Patch _get_retry_after to return a float value
        with patch.object(retry_middleware, "_get_retry_after", return_value=10.0):
            # Act
            result_context = await retry_middleware.process_exception(context)

            # Assert
            assert result_context is context  # Should modify context in-place
            metrics_collector.record_middleware_metric.assert_called_once_with(
                MetricKeys.RETRY_ATTEMPTS
            )

            # Check sleep was called with the correct value (10.0 seconds)
            mock_sleep.assert_called_once_with(10.0)

            assert result_context.error is None  # Error should be cleared
            assert result_context.response is None  # Response should be cleared


# --- New comprehensive test cases for retry middleware ---


@pytest.mark.asyncio
async def test_retry_with_http_date_retry_after(
    retry_middleware, mock_request, retry_config
):
    """Test retry logic with HTTP date format Retry-After header."""
    # Arrange
    # Create HTTP date 30 seconds in the future
    future_time = datetime.now() + timedelta(seconds=30)
    http_date = email.utils.formatdate(
        time.mktime(future_time.timetuple()), localtime=False, usegmt=True
    )

    # Create error with HTTP date in Retry-After
    retryable_error = HTTPError(
        message="Too Many Requests",
        response=SimpleResponse(status_code=429, headers={"Retry-After": http_date}),
    )
    mock_request.method = "GET"

    context = RequestContext(
        request=mock_request,
        config=retry_config,
        error=retryable_error,
        metrics=RequestMetrics(),
        start_time=time.monotonic(),
        request_id="test-http-date",
    )
    metrics_collector = AsyncMock(spec=MetricsCollector)
    context.metrics_collector = metrics_collector

    # Patch is_retryable and sleep
    with (
        patch.object(retry_middleware, "_is_retryable", return_value=True),
        patch("asyncio.sleep", return_value=None) as mock_sleep,
    ):
        # Act
        await retry_middleware.process_exception(context)

        # Assert
        # Sleep should be called with the difference between now and the future date
        # Allow for some timing flexibility in test
        called_seconds = mock_sleep.call_args[0][0]
        assert 25 <= called_seconds <= 35, f"Expected sleep ~30s, got {called_seconds}s"


@pytest.mark.asyncio
async def test_retry_with_complex_backoff_sequence(
    retry_middleware, mock_request, retry_config
):
    """Test retry logic with a sequence of retries demonstrating backoff growth."""
    # Arrange
    retryable_error = ConnectionError("Connection failed")
    mock_request.method = "GET"

    # Create context with config and metrics
    context = RequestContext(
        request=mock_request,
        config=retry_config,
        error=retryable_error,
        metrics=RequestMetrics(),
        start_time=time.monotonic(),
        request_id="test-backoff-sequence",
    )
    metrics_collector = AsyncMock(spec=MetricsCollector)
    context.metrics_collector = metrics_collector

    # Expected backoff times for each retry (without jitter)
    # retry 1: 0.5 * (2^0)
    # retry 2: 0.5 * (2^1)
    # retry 3: 0.5 * (2^2)
    expected_base_backoffs = [0.5, 1.0, 2.0]

    # Mock sleep and record calls
    with (
        patch("asyncio.sleep", return_value=None) as mock_sleep,
        patch.object(retry_middleware, "_is_retryable", return_value=True),
        patch("random.uniform", return_value=0),
    ):  # Remove jitter
        # Act - Perform multiple retries
        for retry_num in range(retry_config.max_retries):
            # Set error before each retry (it gets cleared by the retry process)
            context.error = retryable_error
            context.metrics.retry_attempts = retry_num

            # Perform retry
            await retry_middleware.process_exception(context)

            # Validate sleep time is correct (should grow exponentially)
            assert mock_sleep.call_args[0][0] == expected_base_backoffs[retry_num]

            # Reset mock for next iteration
            mock_sleep.reset_mock()

        # One more retry would exceed max_retries
        context.error = retryable_error
        context.metrics.retry_attempts = retry_config.max_retries

        # Should raise RetryLimitExceeded
        with pytest.raises(RetryLimitExceeded):
            await retry_middleware.process_exception(context)


@pytest.mark.asyncio
async def test_retry_with_adjusted_timeout(retry_middleware, mock_request):
    """Test that timeout gets adjusted for retry attempts when configured."""
    # Arrange
    # Create config with per-attempt timeout enabled
    config = RetryConfig(
        use_per_attempt_timeout=True,
        per_attempt_timeout_factor=0.8,
        retry_exceptions=[ConnectionError],
    )
    retry_middleware = RetryMiddleware(config=config)

    # Mock request with an initial timeout
    mock_request.method = "GET"
    mock_request.config = {"timeout": 10.0}

    # Create context with client config that includes timeout
    context = MagicMock(spec=RequestContext)
    context.request = mock_request
    context.error = ConnectionError("Connection failed")
    context.metrics = MagicMock(spec=RequestMetrics)
    context.metrics.retry_attempts = 0
    context.request_id = "test-timeout-adjustment"
    context.metrics_collector = AsyncMock(spec=MetricsCollector)

    # Create client config with timeout
    client_config = ClientConfig(timeout=10.0, base_url="http://test.com")
    context.config = client_config

    # Patch methods to isolate timeout adjustment
    with (
        patch.object(retry_middleware, "_is_retryable", return_value=True),
        patch("asyncio.sleep", return_value=None),
    ):
        # Act
        await retry_middleware.process_exception(context)

        # Assert
        # Check that the timeout was adjusted
        assert mock_request.config["timeout"] == 8.0  # 10.0 * 0.8


@pytest.mark.asyncio
async def test_retry_with_timeout_config_object(retry_middleware, mock_request):
    """Test timeout adjustment with a TimeoutConfig object instead of simple float."""
    # Arrange
    # Create config with per-attempt timeout enabled
    config = RetryConfig(
        use_per_attempt_timeout=True,
        per_attempt_timeout_factor=0.75,
        retry_exceptions=[ConnectionError],
    )
    retry_middleware = RetryMiddleware(config=config)

    # Mock request
    mock_request.method = "GET"
    mock_request.config = {}

    # Create a TimeoutConfig with a total value
    timeout_config = TimeoutConfig(total=20.0, connect=5.0, read=15.0)

    # Create context with client config that includes timeout config
    context = MagicMock(spec=RequestContext)
    context.request = mock_request
    context.error = ConnectionError("Connection failed")
    context.metrics = MagicMock(spec=RequestMetrics)
    context.metrics.retry_attempts = 0
    context.request_id = "test-timeout-config"
    context.metrics_collector = AsyncMock(spec=MetricsCollector)

    # Create client config with timeout config
    client_config = ClientConfig(timeout=timeout_config, base_url="http://test.com")
    context.config = client_config

    # Patch methods to isolate timeout adjustment
    with (
        patch.object(retry_middleware, "_is_retryable", return_value=True),
        patch("asyncio.sleep", return_value=None),
    ):
        # Act
        await retry_middleware.process_exception(context)

        # Assert
        # Check that the timeout was adjusted based on the total value
        assert mock_request.config["timeout"] == 15.0  # 20.0 * 0.75


@pytest.mark.asyncio
async def test_retry_with_fixed_per_attempt_timeout(retry_middleware, mock_request):
    """Test timeout adjustment with a fixed per-attempt timeout value."""
    # Arrange
    # Create config with per-attempt timeout enabled
    config = RetryConfig(
        use_per_attempt_timeout=True, retry_exceptions=[ConnectionError]
    )
    retry_middleware = RetryMiddleware(config=config)

    # Mock request
    mock_request.method = "GET"
    mock_request.config = {}

    # Create a TimeoutConfig with a per-attempt value
    timeout_config = TimeoutConfig(total=30.0, default_per_attempt=5.0)

    # Create context with client config that includes timeout config
    context = MagicMock(spec=RequestContext)
    context.request = mock_request
    context.error = ConnectionError("Connection failed")
    context.metrics = MagicMock(spec=RequestMetrics)
    context.metrics.retry_attempts = 0
    context.request_id = "test-fixed-timeout"
    context.metrics_collector = AsyncMock(spec=MetricsCollector)

    # Create client config with timeout config
    client_config = ClientConfig(timeout=timeout_config, base_url="http://test.com")
    context.config = client_config

    # Patch methods to isolate timeout adjustment
    with (
        patch.object(retry_middleware, "_is_retryable", return_value=True),
        patch("asyncio.sleep", return_value=None),
    ):
        # Act
        await retry_middleware.process_exception(context)

        # Assert
        # Check that the fixed per-attempt timeout was used
        assert mock_request.config["timeout"] == 5.0


@pytest.mark.asyncio
async def test_retry_multiple_exception_types(mock_request):
    """Test that retry works for multiple configured exception types."""
    # Arrange - Create RetryConfig with multiple exception types
    config = RetryConfig(
        retry_exceptions=[ConnectionError, RequestTimeoutError, ValueError],
        max_retries=3,
    )

    # Create modified client config with our test RetryConfig
    client_config = ClientConfig(base_url="http://test.com", timeout=10.0, retry=config)

    # Create middleware with our config
    retry_middleware = RetryMiddleware(config=config)

    # Create context with retryable exceptions
    exceptions = [
        ConnectionError("Connection failed"),
        RequestTimeoutError("Timeout"),
        ValueError("Value error"),
    ]

    # Test each exception type
    for exception in exceptions:
        # Create a fresh RequestContext for each test to avoid state contamination
        context = RequestContext(
            request=mock_request,
            config=client_config,
            metrics=RequestMetrics(),
            error=exception,
            request_id="retry-test-id",
        )
        context.metrics.retry_attempts = 0
        context.response = None

        # Patch sleep to avoid waiting and force _is_retryable to return True
        with (
            patch("asyncio.sleep", return_value=None) as mock_sleep,
            patch.object(retry_middleware, "_is_retryable", return_value=True),
        ):
            # Act
            result_context = await retry_middleware.process_exception(context)

            # Assert - error should be cleared and sleep should be called
            assert result_context.error is None, (
                f"Error should be cleared for {type(exception).__name__}"
            )
            assert mock_sleep.called, (
                f"Sleep should be called for {type(exception).__name__}"
            )


@pytest.mark.asyncio
async def test_retry_with_different_http_status_codes(mock_request):
    """Test retry behavior with different HTTP status codes."""
    # Arrange - Create RetryConfig with specific retry status codes
    config = RetryConfig(retry_statuses={500, 502, 503, 504, 429}, max_retries=3)

    # Create modified client config with our test RetryConfig
    client_config = ClientConfig(base_url="http://test.com", timeout=10.0, retry=config)

    # Create middleware with our config
    retry_middleware = RetryMiddleware(config=config)

    # Create list of status codes to test (both retryable and non-retryable)
    status_codes = {
        # Retryable status codes
        500: True,
        502: True,
        503: True,
        504: True,
        429: True,
        # Non-retryable status codes
        400: False,
        401: False,
        403: False,
        404: False,
        409: False,
    }

    # Test each status code
    for status_code, should_retry in status_codes.items():
        # Setup HTTPError with specific status code
        error = HTTPError(
            message=f"Status {status_code}",
            response=SimpleResponse(status_code=status_code),
        )

        # Create a fresh RequestContext for each test to avoid state contamination
        context = RequestContext(
            request=mock_request,
            config=client_config,
            metrics=RequestMetrics(),
            error=error,
            request_id=f"retry-test-{status_code}",
        )
        context.metrics.retry_attempts = 0
        context.response = None

        # Patch sleep to avoid waiting and patch _is_retryable to directly check status codes
        with (
            patch("asyncio.sleep", return_value=None) as mock_sleep,
            patch.object(
                retry_middleware,
                "_is_retryable",
                side_effect=lambda ctx: status_code in config.retry_statuses,
            ),
        ):
            # Act
            result_context = await retry_middleware.process_exception(context)

            # Assert
            if should_retry:
                assert result_context.error is None, (
                    f"Error should be cleared for status {status_code}"
                )
                assert mock_sleep.called, (
                    f"Sleep should be called for status {status_code}"
                )
            else:
                assert result_context.error is error, (
                    f"Error should remain for status {status_code}"
                )
                assert not mock_sleep.called, (
                    f"Sleep should not be called for status {status_code}"
                )


@pytest.mark.asyncio
async def test_retry_jitter_randomization(retry_config):
    """Test that retry backoff includes jitter randomization."""
    # Arrange - Create middleware with high jitter ratio
    config = retry_config.model_copy(update={"jitter_ratio": 0.5})
    retry_middleware = RetryMiddleware(config=config)

    # Try multiple calculations to verify randomness
    retry_count = 2
    backoffs = []

    # Calculate backoff multiple times
    for _ in range(20):
        backoff = retry_middleware._calculate_backoff(retry_count)
        backoffs.append(backoff)

    # Expected base backoff without jitter
    base_backoff = config.backoff_factor * (2 ** (retry_count - 1))

    # Assert
    # Check that we got different values (randomization)
    assert len(set(backoffs)) > 1, "Backoffs should vary due to jitter"

    # Check that all values are in expected range
    max_jitter = base_backoff * config.jitter_ratio
    for backoff in backoffs:
        assert base_backoff <= backoff <= base_backoff + max_jitter, (
            f"Backoff {backoff} should be between {base_backoff} and {base_backoff + max_jitter}"
        )


@pytest.mark.asyncio
async def test_retry_error_cause_chain_preservation(
    retry_middleware, mock_request, retry_config
):
    """Test that original error is properly preserved in RetryLimitExceeded exception."""
    # Arrange
    # Create a chain of errors to test cause preservation
    original_error = ConnectionError("Original connection error")
    wrapped_error = HTTPError(
        message="HTTP error wrapping connection error",
        response=SimpleResponse(status_code=500),
        request=mock_request,
    )
    # Set the original error as the cause of the HTTP error
    wrapped_error.__cause__ = original_error

    # Setup context with the wrapped error
    context = RequestContext(
        request=mock_request,
        config=retry_config,
        error=wrapped_error,
        metrics=RequestMetrics(),
        start_time=time.monotonic(),
        request_id="test-error-chain",
    )
    context.metrics.retry_attempts = (
        retry_config.max_retries
    )  # Set to max to trigger limit
    mock_request.method = "GET"

    # Patch is_retryable to return True
    with patch.object(retry_middleware, "_is_retryable", return_value=True):
        # Act & Assert
        with pytest.raises(RetryLimitExceeded) as exc_info:
            await retry_middleware.process_exception(context)

        # The RetryLimitExceeded error should have the wrapped error as its cause
        assert exc_info.value.__cause__ is wrapped_error

        # And that error should have the original error as its cause
        assert exc_info.value.__cause__.__cause__ is original_error
