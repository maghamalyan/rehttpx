import pytest
from unittest.mock import AsyncMock
from typing import Callable

import httpx

from rehttpx.client import AsyncHTTPClient
from rehttpx.config import ClientConfig
from rehttpx.errors import (
    ErrorHandler,
    HttpConnectionError,
    RequestTimeoutError,
    ConnectTimeoutError,
)
from rehttpx.models import Result, RequestContext
from rehttpx.middleware import Middleware
from rehttpx.metrics import MetricsExporter, MetricsCollector
from rehttpx.middleware.metrics import MetricsMiddleware
from rehttpx.middleware.circuit_breaker import CircuitBreakerMiddleware
from rehttpx.middleware.rate_limit import RateLimitMiddleware
from rehttpx.middleware.retry import RetryMiddleware


@pytest.fixture
def mock_httpx_client():
    """Provides a mock httpx.AsyncClient."""
    # In a real scenario, use pytest-httpx or a more detailed AsyncMock
    mock = AsyncMock()
    # Remove the default return value; tests should set it explicitly.
    mock.request = AsyncMock()
    mock.aclose = AsyncMock()
    return mock


@pytest.fixture
def mock_redis_backend():
    """Provides a mock Redis backend (e.g., fakeredis)."""
    # Example using AsyncMock, replace with fakeredis if needed
    mock = AsyncMock()
    mock.get = AsyncMock(return_value=None)  # Default: cache miss
    mock.set = AsyncMock()
    mock.close = AsyncMock()
    # Add other methods as needed (exists, delete, etc.)
    return mock


@pytest.fixture
def default_client_config():
    """Provides a default ClientConfig."""
    # Disable cache by default for basic tests
    config = ClientConfig(base_url="http://test.com")
    config.cache.enabled = False
    return config


@pytest.fixture
def client_with_mock_httpx(default_client_config, mock_httpx_client):
    """Provides an AsyncHTTPClient instance with a mocked httpx client."""
    return AsyncHTTPClient(
        config=default_client_config, _httpx_client_instance=mock_httpx_client
    )


# --- Helper Classes ---
class CustomErrorHandler(ErrorHandler):
    def handle_error(self, context, exc):
        # Dummy implementation for testing
        return super().handle_error(context, exc)


class CustomMetricsExporter(MetricsExporter):
    def __init__(self):
        self.exported_metrics = []

    def export(self, context: RequestContext, collector: MetricsCollector):
        # Dummy implementation for testing
        self.exported_metrics.append((context, collector))
        print(f"Exporting metrics for {context.request_id}")


# --- Dummy Middleware for Testing ---
class DummyMiddleware(Middleware):
    async def handle_request(self, context: RequestContext) -> RequestContext:
        return context

    async def handle_response(self, context: RequestContext) -> RequestContext:
        return context

    async def handle_exception(self, context: RequestContext) -> RequestContext:
        return context


# --- Test Cases ---


def test_client_init_default_config(default_client_config):
    """Test that AsyncHTTPClient initializes correctly with default config."""
    client = AsyncHTTPClient(config=default_client_config)

    assert client is not None
    assert client.config is default_client_config
    # Optionally check for default middleware presence later if needed
    assert hasattr(client, "_http_client")  # Check underlying client exists
    assert client._http_client is not None  # Should be created during init
    assert hasattr(client, "_middleware_chain")
    assert len(client._middleware_chain) > 0  # Default middleware should exist


def test_client_init_custom_error_handler(default_client_config):
    """Test that AsyncHTTPClient initializes with a custom ErrorHandler."""
    custom_handler = CustomErrorHandler()
    client = AsyncHTTPClient(config=default_client_config, error_handler=custom_handler)

    assert client.error_handler is custom_handler


def test_client_init_metrics_exporter(default_client_config):
    """Test that AsyncHTTPClient initializes with a custom MetricsExporter."""
    custom_exporter = CustomMetricsExporter()
    client = AsyncHTTPClient(
        config=default_client_config, metrics_exporter=custom_exporter
    )

    assert client.metrics_exporter is custom_exporter


def test_client_init_override_middlewares(default_client_config):
    """Test that AsyncHTTPClient uses override_middlewares when provided."""
    middleware1 = DummyMiddleware()
    middleware2 = DummyMiddleware()
    override_list = [middleware1, middleware2]

    client = AsyncHTTPClient(
        config=default_client_config, override_middlewares=override_list
    )

    assert client._middleware_chain == override_list


def test_client_init_default_client_id(default_client_config):
    """Test that a default client_id is generated."""
    client1 = AsyncHTTPClient(config=default_client_config)
    client2 = AsyncHTTPClient(config=default_client_config)

    assert hasattr(client1, "_client_id")
    assert isinstance(client1._client_id, str)
    assert client1._client_id.startswith("client_")
    assert client1._client_id != client2._client_id  # Check uniqueness


def test_client_init_provided_client_id(default_client_config):
    """Test that a provided client_id is used."""
    provided_id = "my-test-client-123"
    client = AsyncHTTPClient(config=default_client_config, client_id=provided_id)

    assert client._client_id == provided_id


def test_client_init_default_retry_exceptions(default_client_config):
    """Test default exceptions are added to RetryConfig if missing."""
    # Ensure retry is enabled (by presence of config) but exceptions list is empty
    default_client_config.retry.retry_exceptions = []

    client = AsyncHTTPClient(config=default_client_config)

    expected_exceptions = [RequestTimeoutError, HttpConnectionError]
    assert client.config.retry.retry_exceptions == expected_exceptions


def test_client_init_default_cb_exceptions(default_client_config):
    """Test default exceptions are added to CircuitBreakerConfig if missing."""
    # Ensure CB is enabled but exceptions list is empty
    default_client_config.circuit_breaker.enabled = True
    default_client_config.circuit_breaker.failure_exceptions = []

    client = AsyncHTTPClient(config=default_client_config)

    expected_exceptions = [RequestTimeoutError, HttpConnectionError]
    assert client.config.circuit_breaker.failure_exceptions == expected_exceptions


def test_client_init_inject_httpx_instance(default_client_config, mock_httpx_client):
    """Test initializing the client with a pre-existing httpx instance."""
    client = AsyncHTTPClient(
        config=default_client_config, _httpx_client_instance=mock_httpx_client
    )

    assert client._http_client is mock_httpx_client


def test_client_default_middleware_chain(default_client_config):
    """Test the default middleware chain is built correctly."""
    # Ensure default middlewares are enabled in the config for this test
    # (Default fixture already disables cache)
    default_client_config.metrics.enabled = True  # Default anyway
    default_client_config.circuit_breaker.enabled = True  # Default anyway
    default_client_config.rate_limit.enabled = True  # Default anyway
    default_client_config.retry.max_retries = 3  # Default anyway, presence enables

    client = AsyncHTTPClient(config=default_client_config)

    chain = client._middleware_chain
    assert len(chain) == 4
    assert isinstance(chain[0], MetricsMiddleware)
    assert isinstance(chain[1], CircuitBreakerMiddleware)
    assert isinstance(chain[2], RateLimitMiddleware)
    assert isinstance(chain[3], RetryMiddleware)


def test_client_get_middleware(default_client_config):
    """Test that get_middleware retrieves the correct middleware instance."""
    # Ensure default middlewares are enabled in the config
    default_client_config.metrics.enabled = True
    default_client_config.circuit_breaker.enabled = True
    default_client_config.rate_limit.enabled = True
    # Retry is enabled by presence of config.retry

    client = AsyncHTTPClient(config=default_client_config)

    # Retrieve each middleware and check its type
    metrics_mw = client.get_middleware(MetricsMiddleware)
    assert isinstance(metrics_mw, MetricsMiddleware)

    cb_mw = client.get_middleware(CircuitBreakerMiddleware)
    assert isinstance(cb_mw, CircuitBreakerMiddleware)

    rl_mw = client.get_middleware(RateLimitMiddleware)
    assert isinstance(rl_mw, RateLimitMiddleware)

    retry_mw = client.get_middleware(RetryMiddleware)
    assert isinstance(retry_mw, RetryMiddleware)

    # Test retrieving a non-existent middleware
    class NonExistentMiddleware(Middleware):
        async def handle(self, context: RequestContext, next_call: Callable) -> Result:
            pass  # pragma: no cover

    assert client.get_middleware(NonExistentMiddleware) is None


# --- Request Execution Tests ---
@pytest.mark.asyncio
async def test_client_get_success(default_client_config, mock_httpx_client):
    """Test a successful GET request through the client."""
    url_path = "/api/data"
    full_url = f"{default_client_config.base_url}{url_path.lstrip('/')}"

    # Configure mock response using a real httpx.Response
    mock_request = httpx.Request("GET", full_url)
    mock_response_content = b'{"key": "value"}'
    mock_response = httpx.Response(
        200,
        content=mock_response_content,
        headers={"Content-Type": "application/json"},
        request=mock_request,  # Set the request attribute
    )
    # Mock the aread method if needed by client logic (e.g., for streaming)
    mock_response.aread = AsyncMock()

    mock_httpx_client.request = AsyncMock(return_value=mock_response)

    client = AsyncHTTPClient(
        config=default_client_config, _httpx_client_instance=mock_httpx_client
    )

    # Make the request
    result: Result[httpx.Response] = await client.get(url_path)

    # Assertions
    assert result.response.is_success is True
    assert result.response.status_code == 200
    assert result.error is None
    assert result.response.content == mock_response_content
    assert result.response.json() == {"key": "value"}

    # Check that httpx client was called correctly
    mock_httpx_client.request.assert_awaited_once()


@pytest.mark.asyncio
async def test_client_post_success(default_client_config, mock_httpx_client):
    """Test a successful POST request through the client."""
    url_path = "/api/create"
    full_url = f"{default_client_config.base_url}{url_path.lstrip('/')}"
    post_data = {"name": "test", "value": 123}

    # Configure mock response using a real httpx.Response
    mock_request = httpx.Request("POST", full_url, json=post_data)
    mock_response_content = b'{"id": "xyz", "status": "created"}'
    mock_response = httpx.Response(
        201,
        content=mock_response_content,
        headers={"Content-Type": "application/json"},
        request=mock_request,  # Set the request attribute
    )
    # Mock the aread method if needed
    mock_response.aread = AsyncMock()

    mock_httpx_client.request = AsyncMock(return_value=mock_response)

    client = AsyncHTTPClient(
        config=default_client_config, _httpx_client_instance=mock_httpx_client
    )
    result = await client.post(url_path, json=post_data)

    # Assertions
    assert result.response.is_success is True
    assert result.response.status_code == 201
    assert result.error is None
    assert result.response.content == mock_response_content
    assert result.response.json() == {"id": "xyz", "status": "created"}

    # Verify httpx client was called correctly
    mock_httpx_client.request.assert_awaited_once()


@pytest.mark.asyncio
async def test_client_put_success(default_client_config, mock_httpx_client):
    """Test a successful PUT request through the client."""
    url_path = "/api/update/item1"
    full_url = f"{default_client_config.base_url}{url_path.lstrip('/')}"
    put_data = {"status": "updated"}

    # Configure mock response using a real httpx.Response
    mock_request = httpx.Request("PUT", full_url, json=put_data)
    mock_response_content = b'{"status": "updated", "id": "item1"}'
    mock_response = httpx.Response(
        200,
        content=mock_response_content,
        headers={"Content-Type": "application/json"},
        request=mock_request,
    )
    mock_response.aread = AsyncMock()
    mock_httpx_client.request = AsyncMock(return_value=mock_response)

    client = AsyncHTTPClient(
        config=default_client_config, _httpx_client_instance=mock_httpx_client
    )
    result = await client.put(url_path, json=put_data)

    # Assertions
    assert result.response.is_success is True
    assert result.response.status_code == 200
    assert result.response.content == mock_response_content
    assert result.response.json() == {"status": "updated", "id": "item1"}
    mock_httpx_client.request.assert_awaited_once()


@pytest.mark.asyncio
async def test_client_delete_success(default_client_config, mock_httpx_client):
    """Test a successful DELETE request."""
    url_path = "/api/delete/item1"
    full_url = f"{default_client_config.base_url}{url_path.lstrip('/')}"

    # Configure mock response using a real httpx.Response
    mock_request = httpx.Request("DELETE", full_url)
    # No content expected for 204
    mock_response = httpx.Response(204, request=mock_request)
    mock_response.aread = AsyncMock()
    mock_httpx_client.request = AsyncMock(return_value=mock_response)

    client = AsyncHTTPClient(
        config=default_client_config, _httpx_client_instance=mock_httpx_client
    )
    result = await client.delete(url_path)

    # Assertions
    assert result.response.is_success is True
    assert result.response.status_code == 204
    assert result.response.content == b""  # No content for 204
    mock_httpx_client.request.assert_awaited_once()


@pytest.mark.asyncio
async def test_client_patch_success(default_client_config, mock_httpx_client):
    """Test a successful PATCH request."""
    url_path = "/api/patch/item1"
    full_url = f"{default_client_config.base_url}{url_path.lstrip('/')}"
    patch_data = {"enabled": False}

    # Configure mock response using a real httpx.Response
    mock_request = httpx.Request("PATCH", full_url, json=patch_data)
    mock_response_content = b'{"id": "item1", "enabled": false}'
    mock_response = httpx.Response(
        200,
        content=mock_response_content,
        headers={"Content-Type": "application/json"},
        request=mock_request,
    )
    mock_response.aread = AsyncMock()
    mock_httpx_client.request = AsyncMock(return_value=mock_response)

    client = AsyncHTTPClient(
        config=default_client_config, _httpx_client_instance=mock_httpx_client
    )
    result = await client.patch(url_path, json=patch_data)

    # Assertions
    assert result.response.is_success is True
    assert result.response.status_code == 200
    assert result.response.content == mock_response_content
    assert result.response.json() == {"id": "item1", "enabled": False}
    mock_httpx_client.request.assert_awaited_once()


@pytest.mark.asyncio
async def test_client_head_success(default_client_config, mock_httpx_client):
    """Test a successful HEAD request."""
    url_path = "/api/check/item1"
    full_url = f"{default_client_config.base_url}{url_path.lstrip('/')}"

    # Configure mock response using a real httpx.Response (HEAD has no body)
    mock_request = httpx.Request("HEAD", full_url)
    mock_response = httpx.Response(
        200,
        headers={"Content-Length": "123", "X-Custom-Header": "Value"},
        request=mock_request,
    )
    mock_response.aread = AsyncMock()
    mock_httpx_client.request = AsyncMock(return_value=mock_response)

    client = AsyncHTTPClient(
        config=default_client_config, _httpx_client_instance=mock_httpx_client
    )
    result = await client.head(url_path)

    # Assertions
    assert result.response.is_success is True
    assert result.response.status_code == 200
    assert result.response.content == b""  # No content for HEAD
    assert result.response.headers.get("content-length") == "123"
    assert result.response.headers.get("x-custom-header") == "Value"
    mock_httpx_client.request.assert_awaited_once()


@pytest.mark.asyncio
async def test_client_options_success(default_client_config, mock_httpx_client):
    """Test a successful OPTIONS request."""
    url_path = "/api/resource"
    full_url = f"{default_client_config.base_url}{url_path.lstrip('/')}"

    # Configure mock response using a real httpx.Response
    mock_request = httpx.Request("OPTIONS", full_url)
    mock_response = httpx.Response(
        200, headers={"Allow": "GET, POST, OPTIONS"}, request=mock_request
    )
    mock_response.aread = AsyncMock()
    mock_httpx_client.request = AsyncMock(return_value=mock_response)

    client = AsyncHTTPClient(
        config=default_client_config, _httpx_client_instance=mock_httpx_client
    )
    result = await client.options(url_path)

    # Assertions
    assert result.response.is_success is True
    assert result.response.status_code == 200
    assert result.response.content == b""  # Typically no body for OPTIONS
    assert result.response.headers.get("allow") == "GET, POST, OPTIONS"
    mock_httpx_client.request.assert_awaited_once()


# --- Error Handling Tests ---


@pytest.mark.asyncio
async def test_client_read_timeout(default_client_config, mock_httpx_client):
    """Test that httpx.ReadTimeout is caught and raised as RequestTimeoutError."""
    url_path = "/api/slow"
    full_url = f"{default_client_config.base_url}{url_path.lstrip('/')}"
    mock_request = httpx.Request("GET", full_url)

    # Configure mock to raise ReadTimeout
    mock_httpx_client.request.side_effect = httpx.ReadTimeout(
        "Read operation timed out", request=mock_request
    )

    client = AsyncHTTPClient(
        config=default_client_config, _httpx_client_instance=mock_httpx_client
    )

    # Assert that our custom RequestTimeoutError is raised
    with pytest.raises(RequestTimeoutError) as excinfo:
        await client.get(url_path)

    # Optionally check details of the caught exception
    assert excinfo.value.request is not None
    assert excinfo.value.request.method == "GET"
    assert str(excinfo.value.request.url) == full_url
    assert isinstance(excinfo.value.__cause__, httpx.ReadTimeout)
    mock_httpx_client.request.assert_awaited_once()


@pytest.mark.asyncio
async def test_client_connect_timeout(default_client_config, mock_httpx_client):
    """Test that httpx.ConnectTimeout is caught and raised as ConnectTimeoutError."""
    url_path = "/api/unreachable"
    full_url = f"{default_client_config.base_url}{url_path.lstrip('/')}"
    mock_request = httpx.Request("GET", full_url)

    # Configure mock to raise ConnectTimeout
    mock_httpx_client.request.side_effect = httpx.ConnectTimeout(
        "Connect operation timed out", request=mock_request
    )

    client = AsyncHTTPClient(
        config=default_client_config, _httpx_client_instance=mock_httpx_client
    )

    # Assert that our custom ConnectTimeoutError is raised
    with pytest.raises(ConnectTimeoutError) as excinfo:
        await client.get(url_path)

    # Optionally check details of the caught exception
    assert excinfo.value.request is not None
    assert excinfo.value.request.method == "GET"
    assert str(excinfo.value.request.url) == full_url
    assert isinstance(excinfo.value.__cause__, httpx.ConnectTimeout)
    mock_httpx_client.request.assert_awaited_once()


@pytest.mark.asyncio
async def test_client_overall_timeout(default_client_config, mock_httpx_client):
    """Test that httpx.TimeoutException is caught and raised as RequestTimeoutError."""
    url_path = "/api/overall_timeout"
    full_url = f"{default_client_config.base_url}{url_path.lstrip('/')}"
    mock_request = httpx.Request("GET", full_url)
    very_short_timeout = 0.01  # Represents the conceptual timeout value

    # Configure mock to raise TimeoutException directly
    mock_httpx_client.request.side_effect = httpx.TimeoutException(
        "Overall timeout occurred", request=mock_request
    )

    client = AsyncHTTPClient(
        config=default_client_config, _httpx_client_instance=mock_httpx_client
    )

    # Assert that RequestTimeoutError is raised due to the overall timeout
    with pytest.raises(RequestTimeoutError) as excinfo:
        # Pass the timeout value; httpx would normally use this, but our mock intercepts
        await client.get(url_path, timeout=httpx.Timeout(very_short_timeout))

    # Check that the underlying error from httpx is TimeoutException
    assert excinfo.value.request is not None
    assert excinfo.value.request.method == "GET"
    assert str(excinfo.value.request.url) == full_url
    assert isinstance(excinfo.value.__cause__, httpx.TimeoutException)
    mock_httpx_client.request.assert_awaited_once()
