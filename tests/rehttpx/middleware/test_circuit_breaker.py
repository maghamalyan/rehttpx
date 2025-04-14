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
from rehttpx.middleware.circuit_breaker import CircuitBreakerMiddleware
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
        "rehttpx.middleware.circuit_breaker.GlobalCircuitBreakerManager"
    ) as MockManager:
        mock_manager_instance = MockManager.return_value

        # Configure the mock manager with async methods
        mock_manager_instance.get_client_breaker = AsyncMock(
            return_value=mock_circuit_breaker
        )
        mock_manager_instance.get_host_breaker = AsyncMock(
            return_value=mock_circuit_breaker
        )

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
async def test_middleware_process_request_closed(
    circuit_breaker_middleware, mock_context, mock_circuit_breaker
):
    """Test process_request when breaker is closed."""
    # Arrange
    mock_circuit_breaker.allow_request.return_value = True  # Explicitly set
    # Act
    result_context = await circuit_breaker_middleware.process_request(mock_context)
    # Assert
    mock_circuit_breaker.allow_request.assert_called_once()
    assert result_context == mock_context  # Context should be unchanged
    assert not result_context.metrics.circuit_breaker_opened  # Check metric


@pytest.mark.asyncio
async def test_middleware_process_request_open(
    circuit_breaker_middleware,
    mock_context,
    mock_circuit_breaker,
    mock_metrics_collector,
):
    """Test process_request when breaker is open."""
    # Arrange
    mock_circuit_breaker.allow_request.return_value = False
    # Act & Assert
    with pytest.raises(CircuitBreakerError):
        await circuit_breaker_middleware.process_request(mock_context)

    # Assertions after the exception is caught
    mock_circuit_breaker.allow_request.assert_called_once()

    # Check if the metric was recorded via the collector
    # The process_request implementation now directly sets context.metrics.circuit_breaker_opened
    # and calls the metrics collector if available.
    mock_metrics_collector.record_middleware_metric.assert_called_once_with(
        MetricKeys.CIRCUIT_OPENED
    )
    # Also verify the metric flag in the context was set (though the context is modified within the call)
    # We might need to capture the context from the exception or mock differently if needed.


@pytest.mark.asyncio
async def test_middleware_process_request_excluded(
    circuit_breaker_middleware, mock_context, mock_circuit_breaker
):
    """Test process_request skips check for excluded paths."""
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
    result_context = await middleware.process_request(mock_context)

    # Assert
    mock_circuit_breaker.allow_request.assert_not_called()
    assert result_context == mock_context  # Context should be unchanged


@pytest.mark.asyncio
async def test_middleware_process_response_success(
    circuit_breaker_middleware, mock_context, mock_circuit_breaker
):
    """Test process_response records success."""
    # Arrange
    # Create a mock Response object with a success status code
    mock_response = MagicMock(spec=Response)
    mock_response.status_code = 200
    mock_context.response = mock_response

    # Act
    await circuit_breaker_middleware.process_response(mock_context)

    # Assert
    # Assuming record_success is synchronous based on CircuitBreaker spec
    mock_circuit_breaker.record_success.assert_called_once()
    mock_circuit_breaker.record_failure.assert_not_called()  # Ensure failure wasn't called


@pytest.mark.asyncio
async def test_middleware_process_response_failure_status(
    circuit_breaker_middleware, mock_context, mock_circuit_breaker, default_cb_config
):
    """Test process_response records failure on specific status codes."""
    # Arrange
    # Get a failure status from the default config
    failure_status = list(default_cb_config.failure_statuses)[0]  # Typically 500
    # Create a mock Response object with the failure status code
    mock_response = MagicMock(spec=Response)
    mock_response.status_code = failure_status
    mock_context.response = mock_response

    # Act
    await circuit_breaker_middleware.process_response(mock_context)

    # Assert
    mock_circuit_breaker.record_failure.assert_called_once()
    mock_circuit_breaker.record_success.assert_not_called()


@pytest.mark.asyncio
async def test_middleware_process_response_excluded(
    circuit_breaker_middleware, mock_context, mock_circuit_breaker
):
    """Test process_response skips recording for excluded paths."""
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
    mock_context.response = mock_response

    # Act
    await middleware.process_response(mock_context)

    # Assert
    mock_circuit_breaker.record_success.assert_not_called()
    mock_circuit_breaker.record_failure.assert_not_called()


@pytest.mark.asyncio
async def test_middleware_process_exception_failure_type(
    circuit_breaker_middleware, mock_context, mock_circuit_breaker, default_cb_config
):
    """Test process_exception records failure on specific exception types."""
    # Arrange
    # Get a failure exception type from the default config (e.g., ConnectTimeoutError)
    failure_exception_type = default_cb_config.failure_exceptions[0]
    assert issubclass(failure_exception_type, Exception)  # Basic sanity check

    # Create an instance of the failure exception
    mock_context.error = failure_exception_type("Simulated failure")

    # Act
    await circuit_breaker_middleware.process_exception(mock_context)

    # Assert
    mock_circuit_breaker.record_failure.assert_called_once()
    mock_circuit_breaker.record_success.assert_not_called()  # Ensure success wasn't called


@pytest.mark.asyncio
async def test_middleware_process_exception_failure_http_status(
    circuit_breaker_middleware, mock_context, mock_circuit_breaker, default_cb_config
):
    """Test process_exception records failure on HTTPError with specific status."""
    # Arrange
    # Get a failure status from the default config
    failure_status = list(default_cb_config.failure_statuses)[0]  # Typically 500

    # Create an HTTPError instance with that status code
    # HTTPError requires a message and typically a request/response, mock minimally
    mock_request_for_error = MagicMock(spec=Request)
    mock_response_for_error = MagicMock(spec=Response)
    mock_response_for_error.status_code = failure_status
    mock_context.error = HTTPError(
        f"Simulated HTTP {failure_status}",
        request=mock_request_for_error,
        response=mock_response_for_error,
    )

    # Act
    await circuit_breaker_middleware.process_exception(mock_context)

    # Assert
    mock_circuit_breaker.record_failure.assert_called_once()
    mock_circuit_breaker.record_success.assert_not_called()


@pytest.mark.asyncio
async def test_middleware_process_exception_other(
    circuit_breaker_middleware, mock_context, mock_circuit_breaker
):
    """Test process_exception ignores non-configured errors."""
    # Arrange
    # Create an exception instance that is not configured as a failure
    mock_context.error = ValueError("Some other random error")

    # Act
    await circuit_breaker_middleware.process_exception(mock_context)

    # Assert
    mock_circuit_breaker.record_failure.assert_not_called()
    mock_circuit_breaker.record_success.assert_not_called()  # Also ensure success wasn't called


@pytest.mark.asyncio
async def test_middleware_process_exception_excluded(
    circuit_breaker_middleware, mock_context, mock_circuit_breaker
):
    """Test process_exception skips recording for excluded paths."""
    # Arrange
    # Create a new middleware instance with specific excluded paths
    config = CircuitBreakerConfig(excluded_paths=["/health", "/status/*"])  # Example
    mock_manager = circuit_breaker_middleware._circuit_breaker_manager
    middleware = CircuitBreakerMiddleware(config=config)
    middleware._circuit_breaker_manager = mock_manager  # Inject mock manager

    # Mock the request URL to match an excluded path
    mock_context.request.url = URL("http://testhost.com/health")

    # Set a failure exception that would normally be recorded
    mock_context.error = ConnectTimeoutError(
        "Simulated timeout"
    )  # This should be ignored

    # Act
    await middleware.process_exception(mock_context)

    # Assert
    mock_circuit_breaker.record_failure.assert_not_called()
    mock_circuit_breaker.record_success.assert_not_called()


@pytest.mark.asyncio
async def test_middleware_scope_host(
    default_cb_config, mock_context, mock_circuit_breaker
):
    """Test middleware uses host scope correctly."""
    # Arrange
    config = CircuitBreakerConfig(scope="host")
    # Ensure the URL has a host for the scope check
    mock_context.request.url = URL("http://testhost.com/some/path")

    # Mock the Global Manager
    with patch(
        "rehttpx.middleware.circuit_breaker.GlobalCircuitBreakerManager"
    ) as MockManager:
        mock_manager_instance = MockManager.return_value
        # Configure mock for host breaker with AsyncMock
        mock_manager_instance.get_host_breaker = AsyncMock(
            return_value=mock_circuit_breaker
        )
        mock_manager_instance.get_client_breaker = AsyncMock()

        # Instantiate middleware with host scope config
        middleware = CircuitBreakerMiddleware(config=config)
        # Inject the mocked manager
        middleware._circuit_breaker_manager = mock_manager_instance

        # Act - Call a method that triggers getting the breaker (e.g., process_request)
        # Wrap in try-except in case the mock breaker is 'open'
        try:
            await middleware.process_request(mock_context)
        except CircuitBreakerError:
            pass  # We only care about the call to get_host_breaker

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


@pytest.mark.asyncio
async def test_middleware_scope_client(
    default_cb_config, mock_context, mock_circuit_breaker
):
    """Test middleware uses client scope correctly (default)."""
    # Arrange
    config = default_cb_config.model_copy(update={"scope": "client"})

    # Mock the Global Manager
    with patch(
        "rehttpx.middleware.circuit_breaker.GlobalCircuitBreakerManager"
    ) as MockManager:
        mock_manager_instance = MockManager.return_value
        # Configure mock for client breaker with AsyncMock
        mock_manager_instance.get_client_breaker = AsyncMock(
            return_value=mock_circuit_breaker
        )
        mock_manager_instance.get_host_breaker = AsyncMock()

        # Instantiate middleware
        middleware = CircuitBreakerMiddleware(config=config)
        # Inject the mocked manager
        middleware._circuit_breaker_manager = mock_manager_instance

        # Act - Call a method that triggers getting the breaker (e.g., process_request)
        # Wrap in try-except in case the mock breaker is 'open'
        try:
            await middleware.process_request(mock_context)
        except CircuitBreakerError:
            pass  # We only care about the call to get_client_breaker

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

    # Process multiple requests concurrently
    async def process_request():
        context = create_context()
        try:
            return await middleware.process_request(context)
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

    # Process request
    await middleware.process_request(context)

    # Mock a successful response
    mock_response = Response(
        status_code=200, content=b"Success", request=context.request
    )
    context.response = mock_response

    # Process response
    await middleware.process_response(context)

    # 2. Test failing request path (status code failure)
    # Reset the metrics collector
    metrics_collector.reset_mock()

    # Create new contexts for consecutive calls
    failure_contexts = [create_context() for _ in range(4)]

    # Process all requests (should succeed as circuit not open yet)
    for ctx in failure_contexts[
        :3
    ]:  # First 3 create failures but circuit still allows requests
        await middleware.process_request(ctx)

        # Mock failure response
        mock_failure_response = Response(
            status_code=500, content=b"Failure", request=ctx.request
        )
        ctx.response = mock_failure_response

        # Process response which should record failure
        await middleware.process_response(ctx)

    # The next request should trigger circuit open and raise error
    with pytest.raises(CircuitBreakerError):
        await middleware.process_request(failure_contexts[3])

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
        await middleware.process_request(context)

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

        # This should now be allowed (transition to HALF_OPEN internally)
        await middleware.process_request(half_open_context)

        # Assert the breaker state moved to HALF_OPEN
        assert breaker.state == CircuitState.HALF_OPEN
        # Metric should NOT have been recorded as request was allowed
        metrics_collector.record_middleware_metric.assert_not_awaited()

        # 5. Test circuit closes after successful half-open attempt(s)
        # Mock successful response for the half-open request
        mock_success_response = Response(
            status_code=200, content=b"Success", request=half_open_context.request
        )
        half_open_context.response = mock_success_response

        # Process successful response in half-open state
        await middleware.process_response(half_open_context)

        # Check if circuit closed (depends on half_open_attempts config)
        if config.half_open_attempts == 1:
            assert breaker.state == CircuitState.CLOSED
        else:
            # Requires more successful attempts if half_open_attempts > 1
            assert breaker.state == CircuitState.HALF_OPEN
            # Loop for remaining required attempts
            for _ in range(config.half_open_attempts - 1):
                success_context = create_context()
                await middleware.process_request(success_context)
                success_context.response = Response(
                    status_code=200, content=b"Success", request=success_context.request
                )
                await middleware.process_response(success_context)
            assert breaker.state == CircuitState.CLOSED

    # 6. Test subsequent requests are allowed in CLOSED state
    context = create_context()
    metrics_collector.reset_mock()
    await middleware.process_request(context)
    # Metric should NOT have been recorded
    metrics_collector.record_middleware_metric.assert_not_awaited()
    # Ensure breaker is still the same instance and check its state
    final_breaker = await middleware._get_breaker(context)
    assert final_breaker.state == CircuitState.CLOSED
