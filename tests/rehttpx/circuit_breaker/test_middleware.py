import pytest
import asyncio
import uuid
from unittest.mock import AsyncMock, MagicMock, patch
from httpx import URL

from rehttpx.circuit_breaker import (
    CircuitBreaker,
    CircuitState,
    GlobalCircuitBreakerManager,
)
from rehttpx.circuit_breaker.middleware import CircuitBreakerMiddleware
from rehttpx.config import CircuitBreakerConfig, ClientConfig
from rehttpx.client import Response, Request
from rehttpx.middleware import RequestContext
from rehttpx.errors import CircuitBreakerError, HTTPError, ConnectTimeoutError
from rehttpx.metrics import MetricsCollector, MetricKeys


# --- Fixtures ---
@pytest.fixture
def default_cb_config():
    # Add ConnectTimeoutError to the default failure exceptions for testing
    return CircuitBreakerConfig(failure_exceptions=[ConnectTimeoutError])


# Add default_client_config fixture needed by mock_context
@pytest.fixture
def default_client_config():
    # Provide a base_url
    return ClientConfig(base_url="http://test.com")


@pytest.fixture
def mock_metrics_collector():
    return AsyncMock(spec=MetricsCollector)


@pytest.fixture
def mock_request():
    # Provide required fields for the Request model
    return Request(method="GET", url="http://test.com/")


@pytest.fixture
def mock_context(mock_request, mock_metrics_collector, default_client_config):
    # Need to provide config here as well
    return RequestContext(
        request=mock_request,
        metrics_collector=mock_metrics_collector,
        config=default_client_config,
    )


@pytest.fixture
def call_next_mock():
    """Mock function for the next middleware in the chain."""
    async def _call_next(context):
        # Default implementation just returns the context unchanged
        return context
    return AsyncMock(side_effect=_call_next)


@pytest.fixture
def mock_circuit_breaker():
    # Now using AsyncMock for async methods
    breaker = MagicMock(spec=CircuitBreaker)
    breaker.allow_request = AsyncMock(return_value=True)  # Default to closed
    breaker.record_success = AsyncMock()
    breaker.record_failure = AsyncMock()
    return breaker


@pytest.fixture
def circuit_breaker_middleware(default_cb_config, mock_circuit_breaker):
    """Fixture for CircuitBreakerMiddleware with a mocked manager and breaker."""
    # Patch the GlobalCircuitBreakerManager for the duration of the fixture setup
    # Ensure the config used in this fixture has scope='client'
    client_scope_config = default_cb_config.model_copy(update={"scope": "client"})

    with patch(
        "rehttpx.circuit_breaker.middleware.GlobalCircuitBreakerManager"
    ) as MockManager:
        mock_manager_instance = MockManager.return_value

        # Configure the mock manager with async methods
        mock_manager_instance.get_client_breaker = AsyncMock(
            return_value=mock_circuit_breaker
        )
        mock_manager_instance.get_host_breaker = AsyncMock(
            return_value=mock_circuit_breaker
        )
        
        # Add initialize and shutdown methods as AsyncMocks with proper return values
        mock_manager_instance.initialize = AsyncMock(return_value=None)
        mock_manager_instance.close = AsyncMock(return_value=None)

        # Instantiate the middleware *inside* the patch context
        # This ensures the __init__ method uses the mocked manager
        middleware = CircuitBreakerMiddleware(config=client_scope_config)

        # The middleware should now have the correct mock manager and breaker internally
        # No need for manual injection after instantiation if init uses the manager correctly

        # Reset the mock's call count before yielding to the test,
        # so the test only sees calls made during the test itself.
        mock_manager_instance.reset_mock()

        yield middleware  # Provide the configured middleware to the test


# --- Part 1: CircuitBreaker Logic --- #


@pytest.mark.asyncio
async def test_circuit_breaker_opens_on_threshold():
    """Test breaker opens after reaching the failure threshold."""
    failure_threshold = 3
    recovery_timeout = 10.0
    half_open_attempts = 1
    breaker = CircuitBreaker(failure_threshold, recovery_timeout, half_open_attempts)

    assert breaker.state == CircuitState.CLOSED

    # Record failures up to threshold - 1
    for _ in range(failure_threshold - 1):
        await breaker.record_failure()
        assert breaker.state == CircuitState.CLOSED
        assert await breaker.allow_request() is True

    # Record the final failure to trip the breaker
    await breaker.record_failure()
    assert breaker.state == CircuitState.OPEN
    assert await breaker.allow_request() is False


@pytest.mark.asyncio
async def test_circuit_breaker_allows_request_when_closed():
    """Test breaker allows requests and stays closed on success."""
    breaker = CircuitBreaker(
        failure_threshold=3, recovery_timeout=10.0, half_open_attempts=1
    )

    assert breaker.state == CircuitState.CLOSED
    assert await breaker.allow_request() is True

    # Success should not change the state
    await breaker.record_success()
    assert breaker.state == CircuitState.CLOSED
    assert await breaker.allow_request() is True

    # Failure (below threshold) should not change the state
    await breaker.record_failure()
    assert breaker.state == CircuitState.CLOSED
    assert await breaker.allow_request() is True


@pytest.mark.asyncio
async def test_circuit_breaker_blocks_request_when_open():
    """Test breaker blocks requests when open."""
    failure_threshold = 2
    breaker = CircuitBreaker(
        failure_threshold, recovery_timeout=10.0, half_open_attempts=1
    )

    # Trip the breaker
    for _ in range(failure_threshold):
        await breaker.record_failure()

    assert breaker.state == CircuitState.OPEN
    assert await breaker.allow_request() is False

    # Success should not change the state while open (before timeout)
    await breaker.record_success()
    assert breaker.state == CircuitState.OPEN
    assert await breaker.allow_request() is False

    # Failure should not change the state while open (before timeout)
    await breaker.record_failure()
    assert breaker.state == CircuitState.OPEN
    assert await breaker.allow_request() is False


@pytest.mark.asyncio
@patch("time.monotonic")
async def test_circuit_breaker_moves_to_half_open_after_timeout(mock_monotonic):
    """Test breaker moves from OPEN to HALF_OPEN after timeout."""
    failure_threshold = 2
    recovery_timeout = 10.0
    breaker = CircuitBreaker(failure_threshold, recovery_timeout, half_open_attempts=1)

    # Set initial time
    current_time = 1000.0
    mock_monotonic.return_value = current_time

    # Trip the breaker
    for _ in range(failure_threshold):
        await breaker.record_failure()

    assert breaker.state == CircuitState.OPEN
    assert await breaker.allow_request() is False  # Still open before timeout

    # Advance time, but less than timeout
    mock_monotonic.return_value = current_time + recovery_timeout - 1.0
    assert breaker.state == CircuitState.OPEN  # Should still be OPEN
    assert await breaker.allow_request() is False

    # Advance time past the timeout
    mock_monotonic.return_value = current_time + recovery_timeout
    can_request_after_timeout = await breaker.allow_request()
    assert breaker.state == CircuitState.HALF_OPEN  # Should move to HALF_OPEN
    assert (
        can_request_after_timeout is True
    )  # Should allow the first request in HALF_OPEN


@pytest.mark.asyncio
@patch("time.monotonic")
async def test_circuit_breaker_closes_from_half_open_on_success(mock_monotonic):
    """Test breaker moves from HALF_OPEN to CLOSED on success."""
    failure_threshold = 2
    recovery_timeout = 10.0
    breaker = CircuitBreaker(failure_threshold, recovery_timeout, half_open_attempts=1)

    # Set initial time and trip the breaker
    current_time = 1000.0
    mock_monotonic.return_value = current_time
    for _ in range(failure_threshold):
        await breaker.record_failure()

    # Advance time to reach HALF_OPEN
    mock_monotonic.return_value = current_time + recovery_timeout
    can_request_in_half_open = await breaker.allow_request()
    assert can_request_in_half_open is True  # Should allow the trial request
    assert breaker.state == CircuitState.HALF_OPEN

    # Record success in HALF_OPEN state
    await breaker.record_success()

    # Verify state transitions to CLOSED and resets failures
    assert breaker.state == CircuitState.CLOSED
    assert await breaker.allow_request() is True
    assert breaker.failure_count == 0  # Check if failures are reset


@pytest.mark.asyncio
@patch("time.monotonic")
async def test_circuit_breaker_reopens_from_half_open_on_failure(mock_monotonic):
    """Test breaker moves from HALF_OPEN back to OPEN on failure."""
    failure_threshold = 2
    recovery_timeout = 10.0
    breaker = CircuitBreaker(failure_threshold, recovery_timeout, half_open_attempts=1)

    # Set initial time and trip the breaker
    current_time = 1000.0
    mock_monotonic.return_value = current_time
    for _ in range(failure_threshold):
        await breaker.record_failure()

    # Advance time to reach HALF_OPEN
    half_open_time = current_time + recovery_timeout
    mock_monotonic.return_value = half_open_time
    can_request_in_half_open = await breaker.allow_request()
    assert can_request_in_half_open is True  # Should allow the trial request
    assert breaker.state == CircuitState.HALF_OPEN

    # Record failure in HALF_OPEN state
    failure_time_in_half_open = half_open_time + 1.0  # Simulate failure after 1 sec
    mock_monotonic.return_value = failure_time_in_half_open
    await breaker.record_failure()

    # Verify state transitions back to OPEN and updates last failure time
    assert breaker.state == CircuitState.OPEN
    assert await breaker.allow_request() is False
    assert breaker.last_failure_time == failure_time_in_half_open


# --- Part 2: GlobalCircuitBreakerManager --- #
def test_manager_is_singleton():
    """Verify that GlobalCircuitBreakerManager is a singleton."""
    manager1 = GlobalCircuitBreakerManager()
    manager2 = GlobalCircuitBreakerManager()
    assert manager1 is manager2


@pytest.mark.asyncio
async def test_manager_async_safe_singleton():
    """Verify that GlobalCircuitBreakerManager is safe to create concurrently."""
    import asyncio

    # Create multiple instances concurrently to test thread safety
    async def create_manager():
        return GlobalCircuitBreakerManager()

    # Create 10 managers concurrently
    tasks = [create_manager() for _ in range(10)]
    managers = await asyncio.gather(*tasks)

    # Verify all managers are the same instance
    first_manager = managers[0]
    for manager in managers[1:]:
        assert manager is first_manager, "Managers should be the same instance"

    # Verify that each manager was properly initialized
    assert hasattr(first_manager, "_initialized")
    assert first_manager._initialized is True


@pytest.mark.asyncio
async def test_manager_get_client_breaker():
    """Test getting/creating client-specific breakers."""
    manager = GlobalCircuitBreakerManager()
    client_id_1 = "client1"
    client_id_2 = "client2"

    # Create first breaker
    breaker1 = await manager.get_client_breaker(client_id_1, 3, 10.0, 2)
    assert isinstance(breaker1, CircuitBreaker)

    # Retrieve the same breaker
    breaker1_again = await manager.get_client_breaker(
        client_id_1, 5, 20.0, 3
    )  # Params shouldn't matter for retrieval
    assert breaker1 is breaker1_again

    # Create a different breaker
    breaker2 = await manager.get_client_breaker(client_id_2, 4, 15.0, 1)
    assert isinstance(breaker2, CircuitBreaker)
    assert breaker1 is not breaker2


@pytest.mark.asyncio
async def test_manager_get_host_breaker():
    """Test getting/creating host-specific breakers within a client context."""
    manager = GlobalCircuitBreakerManager()
    client_id_1 = "client1"
    client_id_2 = "client2"
    host_a = "hostA.com"
    host_b = "hostB.com"

    # Create first host breaker for client1
    breaker_c1_hA = await manager.get_host_breaker(client_id_1, host_a, 3, 10.0, 2)
    assert isinstance(breaker_c1_hA, CircuitBreaker)

    # Retrieve same host breaker for client1
    breaker_c1_hA_again = await manager.get_host_breaker(
        client_id_1, host_a, 5, 20.0, 3
    )
    assert breaker_c1_hA is breaker_c1_hA_again

    # Create different host breaker for client1
    breaker_c1_hB = await manager.get_host_breaker(client_id_1, host_b, 4, 15.0, 1)
    assert isinstance(breaker_c1_hB, CircuitBreaker)
    assert breaker_c1_hA is not breaker_c1_hB

    # Create same host breaker for client2
    breaker_c2_hA = await manager.get_host_breaker(client_id_2, host_a, 3, 10.0, 2)
    assert isinstance(breaker_c2_hA, CircuitBreaker)
    assert breaker_c1_hA is not breaker_c2_hA


@pytest.mark.asyncio
async def test_manager_concurrent_breaker_access():
    """Test concurrent access to circuit breakers."""
    import asyncio

    manager = GlobalCircuitBreakerManager()
    client_id = "concurrent_test_client"
    host = "concurrent_test_host.com"

    # Define a task to get a client breaker
    async def get_client_breaker():
        return await manager.get_client_breaker(client_id, 3, 10.0, 2)

    # Define a task to get a host breaker
    async def get_host_breaker():
        return await manager.get_host_breaker(client_id, host, 3, 10.0, 2)

    # Run multiple tasks concurrently to test thread safety
    client_tasks = [get_client_breaker() for _ in range(5)]
    host_tasks = [get_host_breaker() for _ in range(5)]

    # Gather all tasks concurrently
    all_client_breakers = await asyncio.gather(*client_tasks)
    all_host_breakers = await asyncio.gather(*host_tasks)

    # Verify all client breakers are the same instance
    first_client_breaker = all_client_breakers[0]
    for breaker in all_client_breakers[1:]:
        assert breaker is first_client_breaker, (
            "All client breakers should be the same instance"
        )

    # Verify all host breakers are the same instance
    first_host_breaker = all_host_breakers[0]
    for breaker in all_host_breakers[1:]:
        assert breaker is first_host_breaker, (
            "All host breakers should be the same instance"
        )

    # Verify client and host breakers are different instances
    assert first_client_breaker is not first_host_breaker


# --- Part 3: CircuitBreakerMiddleware --- #
@pytest.mark.asyncio
async def test_middleware_init(default_cb_config):
    """Test middleware initialization."""
    middleware = CircuitBreakerMiddleware(config=default_cb_config)
    # Assert individual attributes are set correctly from the config
    assert middleware.failure_threshold == default_cb_config.failure_threshold
    assert middleware.recovery_timeout == default_cb_config.recovery_timeout
    assert middleware.half_open_attempts == default_cb_config.half_open_attempts
    assert middleware.failure_statuses == default_cb_config.failure_statuses
    assert middleware.failure_exceptions == default_cb_config.failure_exceptions
    assert middleware.scope == default_cb_config.scope
    assert middleware.excluded_paths == default_cb_config.excluded_paths
    # Check if excluded patterns are compiled correctly (simple length check for now)
    assert len(middleware._excluded_patterns) == len(default_cb_config.excluded_paths)


@pytest.mark.asyncio
async def test_circuit_closed(
    circuit_breaker_middleware, mock_context, mock_circuit_breaker, call_next_mock
):
    """Test middleware function when breaker is closed."""
    # Arrange
    mock_circuit_breaker.allow_request.return_value = True  # Explicitly set
    
    # Act
    result_context = await circuit_breaker_middleware(mock_context, call_next_mock)
    
    # Assert
    mock_circuit_breaker.allow_request.assert_called_once()
    assert result_context == mock_context  # Context should be unchanged
    assert not result_context.metrics.circuit_breaker_opened  # Check metric
    call_next_mock.assert_called_once_with(mock_context)  # Should continue middleware chain
    
    # If successful response returned, success should be recorded
    if result_context.response and not result_context.error:
        if hasattr(result_context.response, 'status_code') and result_context.response.status_code < 500:
            mock_circuit_breaker.record_success.assert_called_once()


@pytest.mark.asyncio
async def test_circuit_open(
    circuit_breaker_middleware,
    mock_context,
    mock_circuit_breaker,
    mock_metrics_collector,
    call_next_mock,
):
    """Test middleware when breaker is open."""
    # Arrange
    mock_circuit_breaker.allow_request.return_value = False
    
    # Act & Assert
    with pytest.raises(CircuitBreakerError):
        await circuit_breaker_middleware(mock_context, call_next_mock)

    # Assertions after the exception is caught
    mock_circuit_breaker.allow_request.assert_called_once()
    
    # Check if the metric was recorded via the collector
    mock_metrics_collector.record_middleware_metric.assert_called_once_with(
        MetricKeys.CIRCUIT_OPENED
    )
    
    # Verify call_next was NOT called (circuit breaker should prevent it)
    call_next_mock.assert_not_called()


@pytest.mark.asyncio
async def test_excluded_path(
    circuit_breaker_middleware, mock_context, mock_circuit_breaker, call_next_mock
):
    """Test middleware skips check for excluded paths."""
    # Arrange
    # Reconfigure the existing middleware fixture is tricky, so create a new one
    config = CircuitBreakerConfig(excluded_paths=["/health", "/status/*"])  # Example
    # We need the mock manager from the fixture to inject
    mock_manager = circuit_breaker_middleware._circuit_breaker_manager
    middleware = CircuitBreakerMiddleware(config=config)
    middleware._circuit_breaker_manager = mock_manager  # Inject mock manager

    # Mock the request URL to match an excluded path
    # Set the actual URL object, url_str is derived from this
    mock_context.request.url = URL("http://testhost.com/health")

    # Act
    result_context = await middleware(mock_context, call_next_mock)

    # Assert
    mock_circuit_breaker.allow_request.assert_not_called()
    assert result_context == mock_context  # Context should be unchanged
    call_next_mock.assert_called_once_with(mock_context)  # Should continue the middleware chain


@pytest.mark.asyncio
async def test_middleware_response_success(
    circuit_breaker_middleware, mock_context, mock_circuit_breaker, call_next_mock
):
    """Test middleware records success with 200 status code."""
    # Arrange
    # Create a mock Response object with a success status code
    mock_response = MagicMock(spec=Response)
    mock_response.status_code = 200
    
    # Make call_next add this response
    async def _call_next(ctx):
        ctx.response = mock_response
        return ctx
    call_next_mock.side_effect = _call_next
    
    # First ensure the circuit is allowed to proceed
    mock_circuit_breaker.allow_request.return_value = True

    # Act - call the middleware using __call__
    result_context = await circuit_breaker_middleware(mock_context, call_next_mock)

    # Assert
    # Verify success was recorded after successful response
    mock_circuit_breaker.record_success.assert_called_once()
    mock_circuit_breaker.record_failure.assert_not_called()  # Ensure failure wasn't called
    
    # Verify call_next was called
    call_next_mock.assert_called_once_with(mock_context)


@pytest.mark.asyncio
async def test_middleware_response_failure_status(
    circuit_breaker_middleware, mock_context, mock_circuit_breaker, default_cb_config, call_next_mock
):
    """Test middleware records failure on specific status codes."""
    # Arrange
    # Get a failure status from the default config
    failure_status = list(default_cb_config.failure_statuses)[0]  # Typically 500
    # Create a mock Response object with the failure status code
    mock_response = MagicMock(spec=Response)
    mock_response.status_code = failure_status
    
    # Make call_next add this error response
    async def _call_next(ctx):
        ctx.response = mock_response
        return ctx
    call_next_mock.side_effect = _call_next
    
    # First ensure the circuit is allowed to proceed
    mock_circuit_breaker.allow_request.return_value = True

    # Act - call the middleware using __call__
    result_context = await circuit_breaker_middleware(mock_context, call_next_mock)

    # Assert
    mock_circuit_breaker.record_failure.assert_called_once()
    mock_circuit_breaker.record_success.assert_not_called()
    
    # Verify call_next was called
    call_next_mock.assert_called_once_with(mock_context)


@pytest.mark.asyncio
async def test_middleware_response_excluded(
    circuit_breaker_middleware, mock_context, mock_circuit_breaker, call_next_mock
):
    """Test middleware skips recording for excluded paths."""
    # Arrange
    # Create a new middleware instance with specific excluded paths
    config = CircuitBreakerConfig(excluded_paths=["/status", "/metrics/*"])  # Example
    mock_manager = circuit_breaker_middleware._circuit_breaker_manager
    middleware = CircuitBreakerMiddleware(config=config)
    middleware._circuit_breaker_manager = mock_manager  # Inject mock manager

    # Mock the request URL to match an excluded path
    # Set the actual URL object
    mock_context.request.url = URL("http://testhost.com/status")
    
    # Create a mock Response object (status code shouldn't matter)
    mock_response = MagicMock(spec=Response)
    mock_response.status_code = 500  # Normally a failure, but should be ignored
    
    # Make call_next add this error response
    async def _call_next(ctx):
        ctx.response = mock_response
        return ctx
    call_next_mock.side_effect = _call_next

    # Act - call the middleware using __call__
    result_context = await middleware(mock_context, call_next_mock)

    # Assert
    mock_circuit_breaker.record_success.assert_not_called()
    mock_circuit_breaker.record_failure.assert_not_called()
    
    # Verify call_next was called
    call_next_mock.assert_called_once_with(mock_context)


@pytest.mark.asyncio
async def test_middleware_exception_failure_type(
    circuit_breaker_middleware, mock_context, mock_circuit_breaker, default_cb_config, call_next_mock
):
    """Test middleware records failure on specific exception types."""
    # Arrange
    # Get a failure exception type from the default config (e.g., ConnectTimeoutError)
    failure_exception_type = default_cb_config.failure_exceptions[0]
    assert issubclass(failure_exception_type, Exception)  # Basic sanity check

    # Create an instance of the failure exception
    error = failure_exception_type("Simulated failure")
    
    # Make call_next raise this exception
    async def _call_next(ctx):
        raise error
    call_next_mock.side_effect = _call_next
    
    # First ensure the circuit is allowed to proceed
    mock_circuit_breaker.allow_request.return_value = True

    # Act - call the middleware and handle the exception
    try:
        await circuit_breaker_middleware(mock_context, call_next_mock)
    except Exception as e:
        # The exception should be re-raised after recording
        assert isinstance(e, failure_exception_type)

    # Assert
    mock_circuit_breaker.record_failure.assert_called_once()
    mock_circuit_breaker.record_success.assert_not_called()  # Ensure success wasn't called
    
    # Verify call_next was called
    call_next_mock.assert_called_once_with(mock_context)


@pytest.mark.asyncio
async def test_middleware_exception_failure_http_status(
    circuit_breaker_middleware, mock_context, mock_circuit_breaker, default_cb_config, call_next_mock
):
    """Test middleware records failure on HTTPError with specific status."""
    # Arrange
    # Get a failure status from the default config
    failure_status = list(default_cb_config.failure_statuses)[0]  # Typically 500

    # Create an HTTPError instance with that status code
    # HTTPError requires a message and typically a request/response, mock minimally
    mock_request_for_error = MagicMock(spec=Request)
    mock_response_for_error = MagicMock(spec=Response)
    mock_response_for_error.status_code = failure_status
    error = HTTPError(
        f"Simulated HTTP {failure_status}",
        request=mock_request_for_error,
        response=mock_response_for_error,
    )
    
    # Make call_next raise this exception
    async def _call_next(ctx):
        raise error
    call_next_mock.side_effect = _call_next
    
    # First ensure the circuit is allowed to proceed
    mock_circuit_breaker.allow_request.return_value = True

    # Act - call the middleware and handle the exception
    try:
        await circuit_breaker_middleware(mock_context, call_next_mock)
    except Exception as e:
        # The exception should be re-raised after recording
        assert isinstance(e, HTTPError)

    # Assert
    mock_circuit_breaker.record_failure.assert_called_once()
    mock_circuit_breaker.record_success.assert_not_called()
    
    # Verify call_next was called
    call_next_mock.assert_called_once_with(mock_context)


@pytest.mark.asyncio
async def test_middleware_exception_other(
    circuit_breaker_middleware, mock_context, mock_circuit_breaker, call_next_mock
):
    """Test middleware ignores non-configured errors."""
    # Arrange
    # Create an exception instance that is not configured as a failure
    error = ValueError("Some other random error")
    
    # Make call_next raise this exception
    async def _call_next(ctx):
        raise error
    call_next_mock.side_effect = _call_next
    
    # First ensure the circuit is allowed to proceed
    mock_circuit_breaker.allow_request.return_value = True

    # Act - call the middleware and handle the exception
    try:
        await circuit_breaker_middleware(mock_context, call_next_mock)
    except Exception as e:
        # The exception should be re-raised
        assert isinstance(e, ValueError)

    # Assert
    mock_circuit_breaker.record_failure.assert_not_called()
    mock_circuit_breaker.record_success.assert_not_called()  # Also ensure success wasn't called
    
    # Verify call_next was called
    call_next_mock.assert_called_once_with(mock_context)


@pytest.mark.asyncio
async def test_middleware_exception_excluded(
    circuit_breaker_middleware, mock_context, mock_circuit_breaker, call_next_mock
):
    """Test middleware skips recording for excluded paths."""
    # Arrange
    # Create a new middleware instance with specific excluded paths
    config = CircuitBreakerConfig(excluded_paths=["/health", "/status/*"])  # Example
    mock_manager = circuit_breaker_middleware._circuit_breaker_manager
    middleware = CircuitBreakerMiddleware(config=config)
    middleware._circuit_breaker_manager = mock_manager  # Inject mock manager

    # Mock the request URL to match an excluded path
    mock_context.request.url = URL("http://testhost.com/health")

    # Create a failure exception that would normally be recorded
    error = ConnectTimeoutError("Simulated timeout")  # This should be ignored
    
    # Make call_next raise this exception
    async def _call_next(ctx):
        raise error
    call_next_mock.side_effect = _call_next

    # Act - call the middleware and handle the exception
    try:
        await middleware(mock_context, call_next_mock)
    except Exception as e:
        # The exception should be re-raised
        assert isinstance(e, ConnectTimeoutError)

    # Assert
    mock_circuit_breaker.record_failure.assert_not_called()
    mock_circuit_breaker.record_success.assert_not_called()
    
    # Verify call_next was called
    call_next_mock.assert_called_once_with(mock_context)


@pytest.mark.asyncio
async def test_middleware_scope_host(
    default_cb_config, mock_context, mock_circuit_breaker, call_next_mock
):
    """Test middleware uses host scope correctly."""
    # Arrange
    config = CircuitBreakerConfig(scope="host")
    # Ensure the URL has a host for the scope check
    mock_context.request.url = URL("http://testhost.com/some/path")

    # Mock the Global Manager
    with patch(
        "rehttpx.circuit_breaker.middleware.GlobalCircuitBreakerManager"
    ) as MockManager:
        mock_manager_instance = MockManager.return_value
        # Configure mock for host breaker with AsyncMock
        mock_manager_instance.get_host_breaker = AsyncMock(
            return_value=mock_circuit_breaker
        )
        mock_manager_instance.get_client_breaker = AsyncMock()
        
        # Configure the mock circuit breaker
        mock_circuit_breaker.allow_request.return_value = True

        # Instantiate middleware with host scope config
        middleware = CircuitBreakerMiddleware(config=config)
        # Inject the mocked manager
        middleware._circuit_breaker_manager = mock_manager_instance
        
        # Set up a simple call_next function that doesn't modify the response
        # This prevents a second call to _get_breaker in the middleware's response handling
        call_next_mock.side_effect = lambda ctx: ctx
        
        # Verify the initial state
        mock_manager_instance.get_host_breaker.reset_mock()
        mock_manager_instance.get_client_breaker.reset_mock()

        # Act - Call the middleware using __call__
        await middleware(mock_context, call_next_mock)

        # Assert
        # Verify get_host_breaker was called with client_id, host, and config values
        mock_manager_instance.get_host_breaker.assert_called_once_with(
            middleware.client_id,
            "testhost.com",
            config.failure_threshold,
            config.recovery_timeout,
            config.half_open_attempts,
        )
        # Verify get_client_breaker was NOT called
        mock_manager_instance.get_client_breaker.assert_not_called()
        
        # Verify call_next was called
        call_next_mock.assert_called_once_with(mock_context)


@pytest.mark.asyncio
async def test_middleware_scope_client(
    default_cb_config, mock_context, mock_circuit_breaker, call_next_mock
):
    """Test middleware uses client scope correctly (default)."""
    # Arrange
    config = default_cb_config.model_copy(update={"scope": "client"})

    # Mock the Global Manager
    with patch(
        "rehttpx.circuit_breaker.middleware.GlobalCircuitBreakerManager"
    ) as MockManager:
        mock_manager_instance = MockManager.return_value
        # Configure mock for client breaker with AsyncMock
        mock_manager_instance.get_client_breaker = AsyncMock(
            return_value=mock_circuit_breaker
        )
        mock_manager_instance.get_host_breaker = AsyncMock()
        
        # Configure the mock circuit breaker
        mock_circuit_breaker.allow_request.return_value = True

        # Instantiate middleware
        middleware = CircuitBreakerMiddleware(config=config)
        # Inject the mocked manager
        middleware._circuit_breaker_manager = mock_manager_instance
        
        # Set up a simple call_next function that doesn't modify the response
        # This prevents a second call to _get_breaker in the middleware's response handling
        call_next_mock.side_effect = lambda ctx: ctx
        
        # Verify the initial state
        mock_manager_instance.get_client_breaker.reset_mock()
        mock_manager_instance.get_host_breaker.reset_mock()

        # Act - Call the middleware using __call__
        await middleware(mock_context, call_next_mock)

        # Assert
        # Verify get_client_breaker was called with client_id and config values
        mock_manager_instance.get_client_breaker.assert_called_once_with(
            middleware.client_id,
            middleware.failure_threshold,
            middleware.recovery_timeout,
            middleware.half_open_attempts,
        )
        # Verify get_host_breaker was NOT called
        mock_manager_instance.get_host_breaker.assert_not_called()
        
        # Verify call_next was called
        call_next_mock.assert_called_once_with(mock_context)


# --- New comprehensive tests for the circuit breaker middleware ---


@pytest.mark.asyncio
async def test_middleware_complex_state_transitions():
    """Test more complex state transitions for the circuit breaker."""
    # Create an actual circuit breaker for this test
    # Use low thresholds to speed up testing
    breaker = CircuitBreaker(
        failure_threshold=3, recovery_timeout=0.1, half_open_attempts=2
    )

    # Patch the time.monotonic function for precise time control
    with patch("time.monotonic") as mock_time:
        current_time = 1000.0
        mock_time.return_value = current_time

        # 1. Initial state should be CLOSED
        assert breaker.state == CircuitState.CLOSED
        assert await breaker.allow_request() is True

        # 2. Add some failures, but not enough to open
        await breaker.record_failure()
        await breaker.record_failure()
        assert breaker.state == CircuitState.CLOSED

        # 3. Add some successes to reset the count
        await breaker.record_success()
        assert breaker.failure_count == 0

        # 4. Now fail enough times to open the circuit
        await breaker.record_failure()
        await breaker.record_failure()
        await breaker.record_failure()
        assert breaker.state == CircuitState.OPEN
        assert await breaker.allow_request() is False

        # 5. Advance time to move to HALF_OPEN
        current_time += 0.11  # Just over the recovery timeout
        mock_time.return_value = current_time
        assert await breaker.allow_request() is True
        assert breaker.state == CircuitState.HALF_OPEN

        # 6. First success in HALF_OPEN
        await breaker.record_success()
        assert (
            breaker.state == CircuitState.HALF_OPEN
        )  # Still half-open, need 2 successes

        # 7. Second success in HALF_OPEN should close the circuit
        await breaker.record_success()
        assert breaker.state == CircuitState.CLOSED

        # 8. Open the circuit again
        await breaker.record_failure()
        await breaker.record_failure()
        await breaker.record_failure()
        assert breaker.state == CircuitState.OPEN

        # 9. Move to HALF_OPEN
        current_time += 0.11
        mock_time.return_value = current_time
        assert await breaker.allow_request() is True
        assert breaker.state == CircuitState.HALF_OPEN

        # 10. Fail in HALF_OPEN, should go back to OPEN
        await breaker.record_failure()
        assert breaker.state == CircuitState.OPEN
        assert await breaker.allow_request() is False


@pytest.mark.asyncio
async def test_middleware_excluded_paths_pattern_handling():
    """Test the circuit breaker's excluded path pattern matching."""
    # Test with various exclusion patterns
    exclusion_patterns = [
        r"/api/health.*",  # Regex: /api/health followed by anything
        r"/status/.*",  # Regex: /status/ followed by anything
        r"/metrics/[0-9]+",  # Regex pattern with digits only
        r"/internal/[^/]+/admin",  # Regex: /internal/, one or more non-slashes, /admin
    ]

    config = CircuitBreakerConfig(excluded_paths=exclusion_patterns)
    middleware = CircuitBreakerMiddleware(config=config)

    # Should match test cases
    match_cases = [
        "/api/health",
        "/api/health/check",
        "/status/server",
        "/metrics/123",
        "/internal/whatever/admin",
    ]

    # Should not match test cases
    non_match_cases = [
        "/apii/health",
        "/api/status",
        "/metrics/abc",
        "/internal/admin",
    ]

    # Test matching cases
    for url in match_cases:
        assert middleware._is_excluded(url), f"URL {url} should be excluded"

    # Test non-matching cases
    for url in non_match_cases:
        assert not middleware._is_excluded(url), f"URL {url} should not be excluded"


@pytest.mark.asyncio
async def test_middleware_concurrent_request_processing():
    """Test concurrent request processing with the circuit breaker middleware."""
    # Create a fresh circuit breaker middleware with minimal configuration
    config = CircuitBreakerConfig(failure_threshold=5, recovery_timeout=0.1)
    middleware = CircuitBreakerMiddleware(config=config)

    # Create a shared request context template
    base_request = Request(method="GET", url="http://test.example.com/api")
    metrics_collector = AsyncMock(spec=MetricsCollector)
    client_config = ClientConfig(base_url="http://test.example.com")

    # Function to create a new context for each call
    def create_context():
        return RequestContext(
            request=base_request,
            metrics_collector=metrics_collector,
            config=client_config,
        )

    # Simple call_next function that returns the context with a 200 response
    async def simple_call_next(ctx):
        mock_response = MagicMock(spec=Response)
        mock_response.status_code = 200
        ctx.response = mock_response
        return ctx

    # Process multiple requests concurrently
    async def process_request():
        context = create_context()
        call_next = AsyncMock(side_effect=simple_call_next)
        try:
            return await middleware(context, call_next)
        except CircuitBreakerError:
            return "circuit_open"

    # Test with all successful requests
    tasks = [process_request() for _ in range(10)]
    results = await asyncio.gather(*tasks)

    # All should be successful (return a context, not "circuit_open")
    assert all(result != "circuit_open" for result in results)

    # Now create a new middleware where we can manipulate the circuit breaker
    test_breaker = CircuitBreaker(failure_threshold=2, recovery_timeout=0.1)

    # Patch the _get_breaker method to return our test breaker
    with patch.object(middleware, "_get_breaker", return_value=test_breaker):
        # Trip the breaker
        await test_breaker.record_failure()
        await test_breaker.record_failure()
        assert test_breaker.state == CircuitState.OPEN

        # Now process concurrent requests with an open circuit
        tasks = [process_request() for _ in range(10)]
        results = await asyncio.gather(*tasks)

        # All should be rejected
        assert all(result == "circuit_open" for result in results)


@pytest.mark.asyncio
async def test_lifecycle_methods(circuit_breaker_middleware):
    """Test initialize and shutdown lifecycle methods."""
    config = {"key": "value"}  # Some arbitrary config
    
    # Test initialize
    await circuit_breaker_middleware.initialize(config)
    # No specific assertions needed as these are no-op methods
    
    # Test shutdown
    await circuit_breaker_middleware.shutdown()
    # No specific assertions needed as these are no-op methods
    
    # Test protocol compliance
    from rehttpx.middleware.interface import LifecycleMiddleware
    assert isinstance(circuit_breaker_middleware, LifecycleMiddleware)


@pytest.mark.asyncio
async def test_middleware_integration_full_request_lifecycle():
    """Test the full request lifecycle with circuit breaker middleware."""
    from rehttpx.circuit_breaker.breaker import (
        GlobalCircuitBreakerManager,
    )  # Correct the import path

    # Reset the singleton instance to ensure test isolation
    GlobalCircuitBreakerManager._instance = None
    # Create a fresh manager instance for this test
    test_manager = GlobalCircuitBreakerManager()

    # Create a test configuration with specific failure conditions
    config = CircuitBreakerConfig(
        failure_threshold=3,
        recovery_timeout=60.0,  # Increased timeout to prevent test flakiness
        failure_statuses={500, 503},
        failure_exceptions=[ConnectTimeoutError],
    )

    # Create the middleware, injecting the test manager
    middleware = CircuitBreakerMiddleware(config=config, manager=test_manager)

    # Create mock components
    unique_id = uuid.uuid4()
    base_request = Request(method="GET", url=f"http://test.example.com/api/{unique_id}")
    metrics_collector = AsyncMock(spec=MetricsCollector)
    client_config = ClientConfig(base_url="http://test.example.com")

    # Function to create a fresh context for each test
    def create_context():
        return RequestContext(
            request=base_request,
            metrics_collector=metrics_collector,
            config=client_config,
        )

    # 1. Test successful request path
    context = create_context()
    
    # Create a call_next function that adds a successful response
    async def success_call_next(ctx):
        ctx.response = Response(
            status_code=200, content=b"Success", request=ctx.request
        )
        return ctx
    
    success_next = AsyncMock(side_effect=success_call_next)
    
    # Process through middleware
    await middleware(context, success_next)
    success_next.assert_called_once_with(context)

    # 2. Test failing request path (status code failure)
    # Reset the metrics collector
    metrics_collector.reset_mock()

    # Create new contexts for consecutive calls
    failure_contexts = [create_context() for _ in range(4)]
    
    # Create a call_next function that adds a failure response
    async def failure_call_next(ctx):
        ctx.response = Response(
            status_code=500, content=b"Failure", request=ctx.request
        )
        return ctx
    
    # Process first 3 requests (should succeed as circuit not open yet)
    for i in range(3):
        failure_next = AsyncMock(side_effect=failure_call_next)
        await middleware(failure_contexts[i], failure_next)
        failure_next.assert_called_once_with(failure_contexts[i])

    # The next request should trigger circuit open and raise error
    with pytest.raises(CircuitBreakerError):
        await middleware(failure_contexts[3], AsyncMock(side_effect=failure_call_next))

    # Verify that the metrics collector was called for circuit opened
    metrics_collector.record_middleware_metric.assert_called_with(
        MetricKeys.CIRCUIT_OPENED
    )

    # 3. Test circuit remains open during recovery period
    context = create_context()
    metrics_collector.reset_mock()  # Reset mock for this step

    # Explicitly get the breaker instance used by this context
    breaker_for_check = await middleware._get_breaker(context)
    # Assert its state IS open before we expect the exception
    assert breaker_for_check.state == CircuitState.OPEN, (
        f"Breaker state unexpected: {breaker_for_check.state}"
    )

    with pytest.raises(CircuitBreakerError):
        await middleware(context, AsyncMock())

    # Assert that the circuit opened metric was recorded again
    metrics_collector.record_middleware_metric.assert_awaited_once_with(
        MetricKeys.CIRCUIT_OPENED
    )

    # 4. Test circuit half-opens after timeout
    # Use time patching to simulate passage of time
    with patch("time.monotonic") as mock_time:
        # Get the internal breaker instance for state checks and its last failure time
        breaker = await middleware._get_breaker(create_context())
        last_failure_time = (
            breaker.last_failure_time
        )  # Get the actual last failure time
        assert isinstance(last_failure_time, float), (
            "last_failure_time should be a float"
        )

        # Set the mock return value to a time *after* the recovery period
        mock_time.return_value = last_failure_time + config.recovery_timeout + 0.01

        # Create a new context for half-open test
        half_open_context = create_context()
        metrics_collector.reset_mock()  # Reset mock for this step
        
        # Create a call_next that adds a success response
        half_open_next = AsyncMock(side_effect=success_call_next)

        # This should now be allowed (transition to HALF_OPEN internally)
        await middleware(half_open_context, half_open_next)
        half_open_next.assert_called_once_with(half_open_context)

        # Assert the breaker state moved to HALF_OPEN
        assert breaker.state == CircuitState.HALF_OPEN
        # Metric should NOT have been recorded as request was allowed
        metrics_collector.record_middleware_metric.assert_not_awaited()

        # Check if circuit closed (depends on half_open_attempts config)
        if config.half_open_attempts == 1:
            assert breaker.state == CircuitState.CLOSED
        else:
            # Requires more successful attempts if half_open_attempts > 1
            assert breaker.state == CircuitState.HALF_OPEN
            # Loop for remaining required attempts
            for _ in range(config.half_open_attempts - 1):
                success_context = create_context()
                next_mock = AsyncMock(side_effect=success_call_next)
                await middleware(success_context, next_mock)
                next_mock.assert_called_once_with(success_context)
            assert breaker.state == CircuitState.CLOSED

    # 6. Test subsequent requests are allowed in CLOSED state
    context = create_context()
    metrics_collector.reset_mock()
    final_next = AsyncMock(side_effect=success_call_next)
    await middleware(context, final_next)
    # Verify call_next was called
    final_next.assert_called_once_with(context)
    # Metric should NOT have been recorded
    metrics_collector.record_middleware_metric.assert_not_awaited()
    # Ensure breaker is still the same instance and check its state
    final_breaker = await middleware._get_breaker(context)
    assert final_breaker.state == CircuitState.CLOSED
