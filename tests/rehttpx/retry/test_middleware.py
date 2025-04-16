import pytest
import time
import email.utils
from datetime import datetime, timedelta
from unittest.mock import AsyncMock, MagicMock, patch
import logging  # Import logging

# Import necessary classes
from rehttpx.retry.middleware import RetryMiddleware
from rehttpx.config import ClientConfig
from rehttpx import RetryConfig
from rehttpx.client import Response, Request
from rehttpx.models import RequestMetrics
from rehttpx.middleware import RequestContext
from rehttpx.errors import (
    HTTPError,
    RequestTimeoutError,
    RetryLimitExceeded,
    HttpConnectionError,
)
from rehttpx.metrics import MetricsCollector
from pydantic import HttpUrl
from rehttpx.middleware.interface import LifecycleMiddleware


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


@pytest.fixture
def call_next_success():
    """Mock function for the next middleware that succeeds."""

    async def _call_next(context):
        return context

    return AsyncMock(side_effect=_call_next)


@pytest.fixture
def call_next_error(error=None):
    """Mock function for the next middleware that raises an error."""
    if error is None:
        error = HTTPError(
            message="Server Error",
            response=Response(status_code=500),
            request=Request(method="GET", url=HttpUrl("http://test.com")),
        )

    async def _call_next(context):
        raise error

    return AsyncMock(side_effect=_call_next)


# --- Test Cases: Helper Methods --- #


@pytest.mark.parametrize(
    "error, method, expected",
    [
        (
            HTTPError(
                message="Server Error",
                response=Response(
                    status_code=500,
                    request=Request(method="GET", url=HttpUrl("http://test.com")),
                ),
                request=Request(method="GET", url=HttpUrl("http://test.com")),
            ),
            "GET",
            True,
        ),
        (
            HTTPError(
                message="Server Error",
                response=Response(
                    status_code=503,
                    request=Request(method="POST", url=HttpUrl("http://test.com")),
                ),
                request=Request(method="POST", url=HttpUrl("http://test.com")),
            ),
            "POST",
            False,
        ),
        (
            HTTPError(
                message="Client Error",
                response=Response(
                    status_code=400,
                    request=Request(method="GET", url=HttpUrl("http://test.com")),
                ),
                request=Request(method="GET", url=HttpUrl("http://test.com")),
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
                request=Request(method="DELETE", url=HttpUrl("http://test.com")),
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


# --- Tests for middleware __call__ method --- #


@pytest.mark.asyncio
async def test_max_retries_reached(retry_middleware, mock_request, retry_config):
    """Test middleware raises RetryLimitExceeded when max retries is reached."""
    # Arrange - create a retryable error
    retryable_error = HTTPError(
        message="Server Error",
        response=Response(
            status_code=500,
            request=Request(method="GET", url=HttpUrl("http://test.com")),
        ),
        request=Request(method="GET", url=HttpUrl("http://test.com")),
    )

    # Create context with retry count already at max
    context = RequestContext(
        request=mock_request,
        config=retry_config,
        metrics=RequestMetrics(),
        start_time=time.monotonic(),
        request_id="test-max-retries",
    )
    context.metrics.retry_attempts = retry_config.max_retries
    mock_request.method = "GET"  # A retryable method

    # Create a call_next that raises the error
    async def call_next_error(ctx):
        raise retryable_error

    call_next = AsyncMock(side_effect=call_next_error)

    # Patch _is_retryable to return True for this test
    with patch.object(retry_middleware, "_is_retryable", return_value=True):
        with patch("asyncio.sleep", return_value=None):
            # Act & Assert
            with pytest.raises(RetryLimitExceeded) as exc_info:
                await retry_middleware(context, call_next)

            # Assert the original error is preserved
            assert exc_info.value.__cause__ is retryable_error


@pytest.mark.asyncio
async def test_non_retryable_error(retry_middleware, mock_request, retry_config):
    """Test middleware passes through non-retryable errors."""
    # Arrange - create a non-retryable error
    non_retryable_error = ValueError("This error shouldn't be retried")

    # Create context
    context = RequestContext(
        request=mock_request,
        config=retry_config,
        metrics=RequestMetrics(),
        start_time=time.monotonic(),
        request_id="test-non-retryable",
    )
    mock_request.method = "GET"

    # Create a call_next that raises the error
    async def call_next_error(ctx):
        raise non_retryable_error

    call_next = AsyncMock(side_effect=call_next_error)

    # Patch _is_retryable to return False for this test
    with patch.object(retry_middleware, "_is_retryable", return_value=False):
        # Act & Assert - the original error should be raised
        with pytest.raises(ValueError) as exc_info:
            await retry_middleware(context, call_next)

        # Assert the original error is preserved
        assert exc_info.value is non_retryable_error


@pytest.mark.asyncio
@patch("asyncio.sleep", return_value=None)  # Mock sleep
async def test_successful_retry(
    mock_sleep, retry_middleware, mock_request, retry_config
):
    """Test middleware successfully retries and recovers."""
    # Arrange
    # Create context
    context = RequestContext(
        request=mock_request,
        config=retry_config,
        metrics=RequestMetrics(),
        start_time=time.monotonic(),
        request_id="test-successful-retry",
    )
    mock_request.method = "GET"

    # Will fail on first attempt, succeed on second
    first_attempt = True

    async def call_next_mock(ctx):
        nonlocal first_attempt
        if first_attempt:
            first_attempt = False
            raise HTTPError(
                message="Server Error",
                response=Response(
                    status_code=500,
                    request=Request(method="GET", url=HttpUrl("http://test.com")),
                ),
                request=Request(method="GET", url=HttpUrl("http://test.com")),
            )
        # Second attempt succeeds
        return ctx

    call_next = AsyncMock(side_effect=call_next_mock)

    # Patch _is_retryable to return True and _calculate_backoff for deterministic testing
    with (
        patch.object(retry_middleware, "_is_retryable", return_value=True),
        patch.object(retry_middleware, "_calculate_backoff", return_value=0.1),
    ):
        # Act
        result = await retry_middleware(context, call_next)

        # Assert
        assert result is context
        assert mock_sleep.called  # Sleep should be called for backoff
        assert call_next.call_count == 2  # Should be called twice (fail, then succeed)
        assert context.metrics.retry_attempts == 1  # Should record one retry


@pytest.mark.asyncio
@patch("asyncio.sleep", return_value=None)  # Mock sleep
async def test_retry_with_retry_after(
    mock_sleep, retry_middleware, mock_request, retry_config
):
    """Test middleware respects Retry-After header."""
    # Arrange
    # Create context
    context = RequestContext(
        request=mock_request,
        config=retry_config,
        metrics=RequestMetrics(),
        start_time=time.monotonic(),
        request_id="test-retry-after",
    )
    mock_request.method = "GET"

    # Will fail with 429 Too Many Requests and Retry-After header
    retryable_error = HTTPError(
        message="Too Many Requests",
        response=Response(
            status_code=429,
            headers={"Retry-After": "10"},
            request=Request(method="GET", url=HttpUrl("http://test.com")),
        ),
        request=Request(method="GET", url=HttpUrl("http://test.com")),
    )

    # First call raises, second succeeds
    call_count = 0

    async def call_next_mock(ctx):
        nonlocal call_count
        call_count += 1
        if call_count == 1:
            raise retryable_error
        return ctx

    call_next = AsyncMock(side_effect=call_next_mock)

    # Patch methods for deterministic testing
    with (
        patch.object(retry_middleware, "_is_retryable", return_value=True),
        patch.object(retry_middleware, "_get_retry_after", return_value=10.0),
    ):
        # Act
        result = await retry_middleware(context, call_next)

        # Assert
        assert result is context
        mock_sleep.assert_called_once_with(10.0)  # Should sleep for 10 seconds
        assert call_next.call_count == 2  # Should be called twice
        assert context.metrics.retry_attempts == 1  # Should record one retry


@pytest.mark.asyncio
@patch("asyncio.sleep", return_value=None)  # Mock sleep
async def test_timeout_adjustment(mock_sleep, retry_middleware, mock_request):
    """Test timeout adjustment during retries."""
    # Create config with per-attempt timeout enabled
    config = RetryConfig(
        use_per_attempt_timeout=True,
        per_attempt_timeout_factor=0.8,
        retry_exceptions=[HTTPError],
    )
    retry_middleware = RetryMiddleware(config=config)

    # Create context with client config including timeout
    client_config = ClientConfig(timeout=10.0, base_url="http://test.com")
    context = RequestContext(
        request=mock_request,
        config=client_config,
        metrics=RequestMetrics(),
        start_time=time.monotonic(),
        request_id="test-timeout-adjustment",
    )
    mock_request.method = "GET"

    # Error that will trigger retry
    retryable_error = HTTPError(
        message="Server Error",
        response=Response(
            status_code=500,
            request=Request(method="GET", url=HttpUrl("http://test.com")),
        ),
        request=Request(method="GET", url=HttpUrl("http://test.com")),
    )

    # First call raises, second succeeds
    call_count = 0

    async def call_next_mock(ctx):
        nonlocal call_count
        call_count += 1
        if call_count == 1:
            raise retryable_error
        return ctx

    call_next = AsyncMock(side_effect=call_next_mock)

    # Patch methods for deterministic testing
    with (
        patch.object(retry_middleware, "_is_retryable", return_value=True),
        patch.object(retry_middleware, "_calculate_backoff", return_value=0.1),
    ):
        # Act
        result = await retry_middleware(context, call_next)

        # Assert
        assert result is context
        assert mock_request.config["timeout"] == 8.0  # 10.0 * 0.8
        assert call_next.call_count == 2  # Should be called twice


@pytest.mark.asyncio
async def test_lifecycle_methods(retry_middleware):
    """Test initialize and shutdown lifecycle methods."""
    config = {"key": "value"}  # Some arbitrary config

    # Test initialize
    await retry_middleware.initialize(config)
    # No specific assertions needed as these are no-op methods

    # Test shutdown
    await retry_middleware.shutdown()
    # No specific assertions needed as these are no-op methods

    # Test protocol compliance
    assert isinstance(retry_middleware, LifecycleMiddleware)
