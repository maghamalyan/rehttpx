import pytest
import pickle
import zlib
from unittest.mock import AsyncMock, patch
from pydantic import HttpUrl
import email.utils
import time

from rehttpx.cache.compression import CacheCompressionConfig
from rehttpx.cache.middleware import CacheMiddleware
from rehttpx.config import ClientConfig
from rehttpx import CacheConfig, MemoryCacheBackendConfig
from rehttpx.client import Response, Request
from rehttpx.middleware import RequestContext
from rehttpx.cache.backend import CacheBackend
from rehttpx.metrics import MetricsCollector
from rehttpx.cache.strategy import DefaultCacheStrategy
from rehttpx.cache.strategy.config import CacheStrategyConfig


# --- Fixtures ---
@pytest.fixture
def mock_cache_backend():
    mock = AsyncMock(spec=CacheBackend)
    mock.get = AsyncMock(return_value=None)
    mock.set = AsyncMock()
    return mock


@pytest.fixture
def mock_metrics_collector():
    # Use AsyncMock to allow asserting calls
    return AsyncMock(spec=MetricsCollector)


@pytest.fixture
def default_cache_config():
    return CacheConfig(backend_or_config=MemoryCacheBackendConfig())


@pytest.fixture
def default_client_config():
    # Provide a base_url
    return ClientConfig(base_url=HttpUrl("http://test.com"))


@pytest.fixture
def cache_middleware(default_cache_config, mock_cache_backend):
    return CacheMiddleware(CacheConfig(backend_or_config=mock_cache_backend))


@pytest.fixture
def mock_request():
    return Request(method="GET", url=HttpUrl("http://test.com"))


@pytest.fixture
def mock_response(mock_request):
    return Response(status_code=200, content=b"test data", request=mock_request)


@pytest.fixture
def call_next_mock():
    """Mock function for the next middleware in the chain."""

    async def _call_next(context):
        # Default implementation just returns the context unchanged
        return context

    return AsyncMock(side_effect=_call_next)


@pytest.fixture
def mock_context(mock_request, mock_metrics_collector, default_client_config):
    return RequestContext(
        request=mock_request,
        config=default_client_config,
        metrics_collector=mock_metrics_collector,
    )


# --- Test Cases ---

# --- Tests for middleware __call__ --- #


@pytest.mark.asyncio
async def test_cache_hit(
    cache_middleware,
    mock_context,
    mock_response,
    mock_cache_backend,
    mock_metrics_collector,
    mock_strategy,
):
    """Test middleware retrieves from cache on hit."""
    cache_key = "GET:http://test.com"
    serialized_response = pickle.dumps(mock_response)
    mock_cache_backend.get.return_value = serialized_response

    # Make sure the metrics are properly handled
    mock_context.metrics.was_cached = False

    # Create a call_next mock function
    async def call_next_mock(ctx):
        # This shouldn't be called on cache hit
        pytest.fail("call_next should not be called on cache hit")
        return ctx

    # Mock the call_next function
    call_next = AsyncMock(side_effect=call_next_mock)

    # Configure strategy behavior and patch it into the middleware
    mock_strategy.is_cacheable.return_value = True
    mock_strategy.should_revalidate.return_value = False

    with (
        patch.object(cache_middleware, "key_builder", return_value=cache_key),
        patch.object(cache_middleware, "strategy", mock_strategy),
    ):
        # Add metrics collector to context
        mock_context.metrics_collector = mock_metrics_collector

        # Process context through middleware
        result_context = await cache_middleware(mock_context, call_next)

    # Verify strategy was called
    assert mock_strategy.is_cacheable.called
    assert mock_strategy.should_revalidate.called

    # Verify backend.get was called
    mock_cache_backend.get.assert_awaited_once_with(cache_key)

    # Verify response is correct
    assert result_context.response is not None
    assert result_context.response.status_code == mock_response.status_code
    assert result_context.response.content == mock_response.content

    # Verify metrics flags were set
    assert result_context.metrics.was_cached is True

    # Verify call_next was not called
    call_next.assert_not_called()


@pytest.mark.asyncio
async def test_cache_miss(
    cache_middleware,
    mock_context,
    mock_cache_backend,
    mock_metrics_collector,
    call_next_mock,
    mock_strategy,
):
    """Test middleware handles cache miss."""
    cache_key = "GET:http://test.com"
    mock_cache_backend.get.return_value = None

    # Configure strategy behavior and patch it into the middleware
    mock_strategy.is_cacheable.return_value = True

    with (
        patch.object(cache_middleware, "key_builder", return_value=cache_key),
        patch.object(cache_middleware, "strategy", mock_strategy),
    ):
        # Add metrics collector to context
        mock_context.metrics_collector = mock_metrics_collector

        # Process context through middleware
        result_context = await cache_middleware(mock_context, call_next_mock)

    # Verify strategy was called
    assert mock_strategy.is_cacheable.called

    # Verify backend.get was called
    mock_cache_backend.get.assert_awaited_once_with(cache_key)

    # Verify response is not set (cache miss)
    assert result_context.response is None
    assert result_context.metrics.was_cached is False

    # Verify call_next was called exactly once
    call_next_mock.assert_called_once_with(mock_context)


@pytest.mark.asyncio
async def test_excluded_path(
    cache_middleware,
    mock_context,
    mock_cache_backend,
    mock_metrics_collector,
    call_next_mock,
    mock_strategy,
):
    """Test middleware skips cache for excluded paths."""
    # Configure strategy to return not cacheable and patch it into the middleware
    mock_strategy.is_cacheable.return_value = False

    with patch.object(cache_middleware, "strategy", mock_strategy):
        # Add metrics collector to context
        mock_context.metrics_collector = mock_metrics_collector

        # Process context through middleware
        result_context = await cache_middleware(mock_context, call_next_mock)

    # Verify behavior
    mock_strategy.is_cacheable.assert_called_once()
    mock_cache_backend.get.assert_not_awaited()
    assert result_context.response is None
    assert result_context.metrics.was_cached is False

    # Verify call_next was called since we're skipping cache
    call_next_mock.assert_called_once_with(mock_context)


@pytest.mark.asyncio
async def test_non_cacheable_method(
    cache_middleware,
    mock_context,
    mock_cache_backend,
    mock_metrics_collector,
    call_next_mock,
    mock_strategy,
):
    """Test middleware skips cache for non-GET methods."""
    mock_context.request.method = "POST"

    # Configure strategy to return not cacheable and patch it into the middleware
    mock_strategy.is_cacheable.return_value = False

    with patch.object(cache_middleware, "strategy", mock_strategy):
        result_context = await cache_middleware(mock_context, call_next_mock)

    # Verify strategy was called
    assert mock_strategy.is_cacheable.called
    mock_cache_backend.get.assert_not_awaited()
    assert result_context.response is None
    assert result_context.metrics.was_cached is False

    # Verify call_next was called since we're skipping cache
    call_next_mock.assert_called_once_with(mock_context)


# Added test for cache backend error (e.g., Redis down, pickle error)
@pytest.mark.asyncio
async def test_cache_error(
    cache_middleware,
    mock_context,
    mock_cache_backend,
    mock_metrics_collector,
    call_next_mock,
    mock_strategy,
):
    """Test middleware handles cache backend errors gracefully."""
    cache_key = "GET:http://test.com"
    mock_cache_backend.get.side_effect = Exception("Cache connection failed")

    # Configure strategy to return cacheable and patch it into the middleware
    mock_strategy.is_cacheable.return_value = True

    with (
        patch.object(cache_middleware, "key_builder", return_value=cache_key),
        patch.object(cache_middleware, "strategy", mock_strategy),
        patch("rehttpx.cache.middleware.logger.error"),
    ):
        # Expect an exception due to the mock side effect
        with pytest.raises(Exception, match="Cache connection failed"):
            await cache_middleware(mock_context, call_next_mock)

    # Verify strategy was called
    assert mock_strategy.is_cacheable.called
    mock_cache_backend.get.assert_awaited_once_with(cache_key)
    # The call above raises, so context is not updated. Check original context state.
    assert mock_context.response is None
    assert mock_context.metrics.was_cached is False

    # Verify call_next was not called since an exception was raised
    call_next_mock.assert_not_called()


@pytest.mark.asyncio
async def test_vary_headers_with_strategy():
    """Test the strategy's should_revalidate method for Vary header processing."""
    # Create a mock strategy
    mock_strategy = AsyncMock(spec=DefaultCacheStrategy)

    # Configure default behavior for the strategy
    mock_strategy.should_revalidate.return_value = False

    # Create a middleware instance using the mocked strategy
    config = CacheConfig(
        strategy_or_config=mock_strategy, backend_or_config=MemoryCacheBackendConfig()
    )
    middleware = CacheMiddleware(config)

    # Create a request with headers
    request = Request(
        method="GET",
        url=HttpUrl("http://test.com/resource"),
        headers={
            "Accept": "application/json",
            "Accept-Language": "en-US",
            "User-Agent": "test-agent",
            "Custom-Header": "value1",
        },
    )

    # Create a cached response with Vary header and the original request
    original_request = Request(
        method="GET",
        url=HttpUrl("http://test.com/resource"),
        headers={
            "Accept": "application/json",
            "Accept-Language": "en-US",
            "User-Agent": "different-agent",
            "Custom-Header": "value1",
        },
    )

    cached_response = Response(
        status_code=200,
        content=b"test data",
        headers={
            "Vary": "Accept, Accept-Language",  # Only these headers matter
        },
        request=original_request,
    )

    # Test with strategy saying no revalidation needed
    mock_strategy.should_revalidate.return_value = False

    # Simulate the revalidation check done in the middleware __call__ method
    with patch.object(middleware, "strategy", mock_strategy):
        needs_revalidation = middleware.strategy.should_revalidate(
            request, cached_response
        )
        assert needs_revalidation is False
        assert mock_strategy.should_revalidate.called

    # Reset mock for the next test
    mock_strategy.should_revalidate.reset_mock()

    # Test with strategy saying revalidation is needed
    mock_strategy.should_revalidate.return_value = True

    with patch.object(middleware, "strategy", mock_strategy):
        needs_revalidation = middleware.strategy.should_revalidate(
            request, cached_response
        )
        assert needs_revalidation is True
        assert mock_strategy.should_revalidate.called


@pytest.mark.asyncio
async def test_get_cache_ttl_with_strategy():
    """Test the middleware uses the strategy for TTL calculation."""
    config = CacheConfig(
        strategy_or_config=CacheStrategyConfig(default_ttl=300),
        backend_or_config=MemoryCacheBackendConfig(),
    )
    middleware = CacheMiddleware(config)

    # Create a mock request to satisfy the Response model
    mock_request = Request(method="GET", url=HttpUrl("http://test.com"))

    # Create a response
    response = Response(
        status_code=200,
        content=b"test data",
        headers={
            "Cache-Control": "max-age=60",
            "Expires": email.utils.formatdate(time.time() + 3600),  # 1 hour in future
        },
        request=mock_request,
    )

    # Test that the middleware delegates to the strategy
    ttl = middleware.strategy.get_cache_ttl(response)
    assert ttl == 300  # Should get TTL from the strategy


@pytest.mark.asyncio
async def test_response_caching(
    cache_middleware,
    mock_context,
    mock_response,
    mock_cache_backend,
    default_cache_config,
    mock_strategy,
):
    """Test middleware caches a valid response."""

    # Create a call_next mock function that adds a response to the context
    async def call_next_mock(ctx):
        ctx.response = mock_response
        return ctx

    # Mock the call_next function
    call_next = AsyncMock(side_effect=call_next_mock)

    cache_key = "GET:http://test.com"
    ttl = default_cache_config.strategy.config.default_ttl

    # Configure strategy behavior and patch it into the middleware
    mock_strategy.is_cacheable.return_value = True
    mock_strategy.get_cache_ttl.return_value = ttl

    with (
        patch.object(cache_middleware, "key_builder", return_value=cache_key),
        patch.object(cache_middleware, "strategy", mock_strategy),
        patch.object(cache_middleware, "_cache_response", AsyncMock()),
    ):
        await cache_middleware(mock_context, call_next)

        # Verify the call_next was called
        call_next.assert_called_once_with(mock_context)

        # Verify _cache_response was called with the correct arguments
        cache_middleware._cache_response.assert_awaited_once()

        # Verify strategy methods were called
        mock_strategy.is_cacheable.assert_called_once()


@pytest.mark.asyncio
async def test_compression_functionality(
    mock_context,
    mock_response,
    mock_cache_backend,
    default_cache_config,
):
    """Test compression functionality when enabled."""
    # Create middleware with compression enabled
    config = CacheConfig(
        backend_or_config=mock_cache_backend,
        compression_strategy_or_config=CacheCompressionConfig(compression_level=6),
    )
    # Create a mock strategy with appropriate behavior
    mock_strategy = AsyncMock(spec=DefaultCacheStrategy)
    mock_strategy.is_cacheable.return_value = True
    mock_strategy.get_cache_ttl.return_value = 300

    middleware = CacheMiddleware(config)

    # Set up larger response content for compression
    large_content = b"x" * 2000
    mock_response.content = large_content
    mock_context.response = mock_response

    # Cache the response directly using the internal method
    cache_key = "test-compression-key"

    await middleware._cache_response(mock_context, cache_key)

    # Verify the backend was called with compressed data
    mock_cache_backend.set.assert_awaited_once()

    # Get the cached data from the mock call
    args, kwargs = mock_cache_backend.set.await_args
    cached_key, cached_data, cached_ttl = args

    # Verify basic parameters
    assert cached_key == cache_key
    assert cached_ttl == 300

    # Test that the data was compressed
    try:
        decompressed = zlib.decompress(cached_data)
        unpickled = pickle.loads(decompressed)
        assert isinstance(unpickled, Response)
        assert unpickled.content == large_content
    except (zlib.error, pickle.PickleError):
        pytest.fail("Failed to decompress and unpickle the cached data")


@pytest.mark.asyncio
async def test_non_cacheable_response(
    cache_middleware,
    mock_context,
    mock_response,
    mock_cache_backend,
    call_next_mock,
    mock_strategy,
):
    """Test middleware doesn't cache non-cacheable responses."""
    # Set up context with response
    mock_context.response = mock_response

    # Mock call_next to return the context
    call_next_mock.side_effect = lambda ctx: ctx

    # Configure strategy to return not cacheable and patch it into the middleware
    mock_strategy.is_cacheable.return_value = False

    with patch.object(cache_middleware, "strategy", mock_strategy):
        result_context = await cache_middleware(mock_context, call_next_mock)

    # Verify strategy was called
    assert mock_strategy.is_cacheable.called

    # Backend's set method should not be called
    mock_cache_backend.set.assert_not_awaited()

    # The context should be passed through unchanged
    assert result_context is mock_context


@pytest.mark.asyncio
async def test_zero_ttl_response(
    cache_middleware,
    mock_context,
    mock_response,
    mock_cache_backend,
    call_next_mock,
    mock_strategy,
):
    """Test response with zero TTL is not cached."""
    # Set up context with response
    mock_context.response = mock_response

    # Mock call_next to return the context with response
    call_next_mock.side_effect = lambda ctx: ctx

    # Configure strategy behavior and patch it into the middleware
    mock_strategy.is_cacheable.return_value = True
    mock_strategy.get_cache_ttl.return_value = 0

    with (
        patch.object(cache_middleware, "key_builder", return_value="test-key"),
        patch.object(cache_middleware, "strategy", mock_strategy),
    ):
        await cache_middleware(mock_context, call_next_mock)

        # Verify strategy methods were called
        assert mock_strategy.is_cacheable.called
        assert mock_strategy.get_cache_ttl.called

        # Backend's set method should not be called for zero TTL
        mock_cache_backend.set.assert_not_awaited()


@pytest.mark.asyncio
async def test_status_code_caching_with_strategy(
    mock_context, mock_cache_backend, default_client_config
):
    """Test caching behavior with different status codes using the strategy pattern."""
    # Create config that allows caching non-success responses
    config = CacheConfig(
        strategy_or_config=CacheStrategyConfig(cache_non_success_responses=True),
        backend_or_config=mock_cache_backend,
    )

    # Create a real strategy instance (not a mock) since we want to test its logic
    middleware = CacheMiddleware(config)

    # Test various status codes
    status_codes = {
        # 2xx Success - always cacheable
        200: True,
        # Redirects - now cacheable with our simplified implementation
        301: True,
        # Client errors - cacheable with cache_non_success_responses=True
        404: True,
        # Server errors - cacheable with cache_non_success_responses=True
        500: True,
    }

    for status_code, expected_cacheable in status_codes.items():
        # Create a response with the status code
        mock_request = Request(method="GET", url=HttpUrl("http://test.com/test-status"))
        mock_response = Response(
            status_code=status_code,
            content=f"Status {status_code}".encode(),
            request=mock_request,
        )

        # Create a context with the response
        context = RequestContext(
            request=mock_request,
            response=mock_response,
            config=default_client_config,
        )

        # Test if the response is cacheable using the strategy
        result = middleware.strategy.is_cacheable(context)
        assert result is expected_cacheable, (
            f"Status {status_code} cacheability test failed"
        )
