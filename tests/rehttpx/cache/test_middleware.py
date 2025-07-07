"""Comprehensive tests for the cache middleware."""

import pickle
from unittest.mock import Mock, AsyncMock, patch
import pytest
import httpx

from rehttpx.cache.middleware import CacheMiddleware
from rehttpx.cache.config import CacheConfig
from rehttpx.cache.backend.interface import CacheBackend
from rehttpx.cache.strategy.interface import CacheStrategy
from rehttpx.cache.key_builder.interface import CacheKeyBuilder
from rehttpx.cache.compression.interface import CacheCompressionStrategy
from rehttpx.middleware.context import RequestContext
from rehttpx.request import Request
from rehttpx.response import Response


def create_test_request(method="GET", url="https://api.example.com/test"):
    """Helper to create test requests."""
    return Request(method, url)


def create_test_response(status_code=200, content=b"test content"):
    """Helper to create test responses using real httpx.Response wrapped in rehttpx.Response."""
    httpx_response = httpx.Response(
        status_code=status_code,
        content=content,
        request=httpx.Request("GET", "https://api.example.com"),
    )
    return Response(httpx_response)


def create_test_context(request=None, response=None):
    """Helper to create test RequestContext with real objects."""
    from unittest.mock import Mock
    from rehttpx.client.client import ReClient

    if request is None:
        request = create_test_request()

    # Mock only the client since we don't need full client functionality for these tests
    mock_client = Mock(spec=ReClient)

    context = RequestContext(client=mock_client, request=request, response=response)
    return context


class TestCacheMiddlewareInitialization:
    """Test CacheMiddleware initialization."""

    def test_basic_initialization(self):
        """Test basic middleware initialization."""
        # Create mock config that returns mock instances
        config = Mock(spec=CacheConfig)
        mock_backend = Mock(spec=CacheBackend)
        mock_strategy = Mock(spec=CacheStrategy)
        mock_key_builder = Mock(spec=CacheKeyBuilder)
        mock_compression = Mock(spec=CacheCompressionStrategy)

        config.get_backend.return_value = mock_backend
        config.get_strategy.return_value = mock_strategy
        config.get_key_builder.return_value = mock_key_builder
        config.get_compression_strategy.return_value = mock_compression

        middleware = CacheMiddleware(config)

        assert middleware.backend is mock_backend
        assert middleware.strategy is mock_strategy
        assert middleware.key_builder is mock_key_builder
        assert middleware.compression is mock_compression

        # Verify config methods were called
        config.get_backend.assert_called_once()
        config.get_strategy.assert_called_once()
        config.get_key_builder.assert_called_once()
        config.get_compression_strategy.assert_called_once()

    def test_initialization_with_none_compression(self):
        """Test initialization when compression strategy is None."""
        config = Mock(spec=CacheConfig)
        config.get_backend.return_value = Mock(spec=CacheBackend)
        config.get_strategy.return_value = Mock(spec=CacheStrategy)
        config.get_key_builder.return_value = Mock(spec=CacheKeyBuilder)
        config.get_compression_strategy.return_value = None

        middleware = CacheMiddleware(config)

        assert middleware.compression is None


class TestCacheMiddlewareLifecycle:
    """Test CacheMiddleware lifecycle methods."""

    async def test_initialize(self):
        """Test middleware initialization."""
        mock_backend = AsyncMock(spec=CacheBackend)
        config = Mock(spec=CacheConfig)
        config.get_backend.return_value = mock_backend
        config.get_strategy.return_value = Mock(spec=CacheStrategy)
        config.get_key_builder.return_value = Mock(spec=CacheKeyBuilder)
        config.get_compression_strategy.return_value = None

        middleware = CacheMiddleware(config)
        await middleware.initialize()

        mock_backend.initialize.assert_called_once()

    async def test_shutdown(self):
        """Test middleware shutdown."""
        mock_backend = AsyncMock(spec=CacheBackend)
        config = Mock(spec=CacheConfig)
        config.get_backend.return_value = mock_backend
        config.get_strategy.return_value = Mock(spec=CacheStrategy)
        config.get_key_builder.return_value = Mock(spec=CacheKeyBuilder)
        config.get_compression_strategy.return_value = None

        middleware = CacheMiddleware(config)
        await middleware.shutdown()

        mock_backend.close.assert_called_once()


class TestCacheMiddlewareCallMethod:
    """Test the main middleware __call__ method."""

    def setup_method(self):
        """Set up common test fixtures."""
        self.mock_backend = AsyncMock(spec=CacheBackend)
        self.mock_strategy = Mock(spec=CacheStrategy)
        self.mock_key_builder = Mock(spec=CacheKeyBuilder)
        self.mock_compression = Mock(spec=CacheCompressionStrategy)

        config = Mock(spec=CacheConfig)
        config.get_backend.return_value = self.mock_backend
        config.get_strategy.return_value = self.mock_strategy
        config.get_key_builder.return_value = self.mock_key_builder
        config.get_compression_strategy.return_value = self.mock_compression

        self.middleware = CacheMiddleware(config)

        # Create real request and context using helper functions
        self.request = create_test_request("GET", "https://example.com/api/test")
        self.context = create_test_context(request=self.request)

        self.mock_call_next = AsyncMock()

    async def test_not_cacheable_bypasses_cache(self):
        """Test that non-cacheable requests bypass the cache."""
        self.mock_strategy.is_cacheable.return_value = False

        returned_context = Mock(spec=RequestContext)
        self.mock_call_next.return_value = returned_context

        result = await self.middleware(self.context, self.mock_call_next)

        assert result is returned_context
        self.mock_strategy.is_cacheable.assert_called_once_with(self.context)
        self.mock_call_next.assert_called_once_with(self.context)

        # Cache operations should not be called
        self.mock_key_builder.assert_not_called()
        self.mock_backend.get.assert_not_called()

    async def test_cache_miss_proceeds_to_next(self):
        """Test cache miss behavior."""
        self.mock_strategy.is_cacheable.return_value = True
        self.mock_key_builder.return_value = "test-cache-key"
        self.mock_backend.get.return_value = None  # Cache miss
        self.mock_strategy.get_cache_ttl.return_value = (
            3600  # Valid TTL for caching response
        )
        self.middleware.compression = None  # Disable compression for this test

        response = create_test_response(status_code=200, content=b"response content")

        async def mock_call_next(context):
            # Simulate next middleware setting the response on the same context
            context.response = response
            return context

        self.mock_call_next.side_effect = mock_call_next

        with patch("rehttpx.cache.middleware.record_latency") as mock_record_latency:
            mock_record_latency.return_value.__aenter__ = AsyncMock()
            mock_record_latency.return_value.__aexit__ = AsyncMock()

            result = await self.middleware(self.context, self.mock_call_next)

        assert result is self.context
        # is_cacheable is called twice: once for request caching check, once for response caching
        assert self.mock_strategy.is_cacheable.call_count == 2
        self.mock_key_builder.assert_called_once_with(self.request)
        self.mock_backend.get.assert_called_once_with("test-cache-key")
        self.mock_call_next.assert_called_once_with(self.context)

    async def test_cache_hit_returns_cached_response(self):
        """Test cache hit behavior."""
        self.mock_strategy.is_cacheable.return_value = True
        self.mock_key_builder.return_value = "test-cache-key"
        self.middleware.compression = None  # Disable compression for this test

        # Create a real response that can be pickled
        cached_response = create_test_response(
            status_code=200, content=b"cached content"
        )

        # Serialize the response
        cached_data = pickle.dumps(cached_response)
        self.mock_backend.get.return_value = cached_data

        # Mock strategy to not require revalidation
        self.mock_strategy.should_revalidate.return_value = False

        with patch("rehttpx.cache.middleware.record_latency") as mock_record_latency:
            mock_record_latency.return_value.__aenter__ = AsyncMock()
            mock_record_latency.return_value.__aexit__ = AsyncMock()

            result = await self.middleware(self.context, self.mock_call_next)

        assert result is self.context
        assert self.context.response.status_code == cached_response.status_code
        assert self.context.response.content == cached_response.content

        # Verify should_revalidate was called with request and deserialized response
        self.mock_strategy.should_revalidate.assert_called_once()
        call_args = self.mock_strategy.should_revalidate.call_args[0]
        assert call_args[0] is self.request
        assert call_args[1].status_code == cached_response.status_code
        assert call_args[1].content == cached_response.content
        self.mock_call_next.assert_not_called()  # Should not proceed to next middleware

    async def test_cache_hit_with_compression(self):
        """Test cache hit with compressed data."""
        self.mock_strategy.is_cacheable.return_value = True
        self.mock_key_builder.return_value = "test-cache-key"

        # Create a real response that can be pickled
        cached_response = create_test_response(
            status_code=200, content=b"cached content"
        )

        # Simulate compressed data
        serialized_data = pickle.dumps(cached_response)
        compressed_data = b"compressed_data"

        self.mock_backend.get.return_value = compressed_data
        self.mock_compression.decompress.return_value = serialized_data
        self.mock_strategy.should_revalidate.return_value = False

        with patch("rehttpx.cache.middleware.record_latency") as mock_record_latency:
            mock_record_latency.return_value.__aenter__ = AsyncMock()
            mock_record_latency.return_value.__aexit__ = AsyncMock()

            result = await self.middleware(self.context, self.mock_call_next)

        assert result is self.context
        assert self.context.response.status_code == cached_response.status_code
        assert self.context.response.content == cached_response.content

        self.mock_compression.decompress.assert_called_once_with(compressed_data)

    async def test_cache_hit_requires_revalidation(self):
        """Test cache hit that requires revalidation."""
        self.mock_strategy.is_cacheable.return_value = True
        self.mock_key_builder.return_value = "test-cache-key"
        self.middleware.compression = None  # Disable compression for this test

        # Create a real response that can be pickled
        cached_response = create_test_response(
            status_code=200, content=b"cached content"
        )

        cached_data = pickle.dumps(cached_response)
        self.mock_backend.get.return_value = cached_data

        # Mock strategy to require revalidation
        self.mock_strategy.should_revalidate.return_value = True
        self.mock_strategy.get_cache_ttl.return_value = (
            3600  # Valid TTL for response from call_next
        )

        response = create_test_response(status_code=200, content=b"revalidated content")

        async def mock_call_next(context):
            # Simulate next middleware setting the response on the same context
            context.response = response
            return context

        self.mock_call_next.side_effect = mock_call_next

        with patch("rehttpx.cache.middleware.record_latency") as mock_record_latency:
            mock_record_latency.return_value.__aenter__ = AsyncMock()
            mock_record_latency.return_value.__aexit__ = AsyncMock()

            result = await self.middleware(self.context, self.mock_call_next)

        assert result is self.context
        # Verify should_revalidate was called with request and deserialized response
        self.mock_strategy.should_revalidate.assert_called_once()
        call_args = self.mock_strategy.should_revalidate.call_args[0]
        assert call_args[0] is self.request
        assert call_args[1].status_code == cached_response.status_code
        assert call_args[1].content == cached_response.content
        self.mock_call_next.assert_called_once_with(self.context)

    async def test_decompression_error_propagates(self):
        """Test that decompression errors are properly propagated."""
        self.mock_strategy.is_cacheable.return_value = True
        self.mock_key_builder.return_value = "test-cache-key"

        compressed_data = b"invalid_compressed_data"
        self.mock_backend.get.return_value = compressed_data
        self.mock_compression.decompress.side_effect = Exception("Decompression failed")

        with patch("rehttpx.cache.middleware.record_latency") as mock_record_latency:
            mock_record_latency.return_value.__aenter__ = AsyncMock()
            mock_record_latency.return_value.__aexit__ = AsyncMock()

            with pytest.raises(Exception, match="Decompression failed"):
                await self.middleware(self.context, self.mock_call_next)

    async def test_deserialization_error_propagates(self):
        """Test that deserialization errors are properly propagated."""
        self.mock_strategy.is_cacheable.return_value = True
        self.mock_key_builder.return_value = "test-cache-key"

        # Return invalid serialized data
        self.mock_backend.get.return_value = b"invalid_pickle_data"
        self.mock_compression = None  # No compression
        self.middleware.compression = None

        with patch("rehttpx.cache.middleware.record_latency") as mock_record_latency:
            mock_record_latency.return_value.__aenter__ = AsyncMock()
            mock_record_latency.return_value.__aexit__ = AsyncMock()

            with pytest.raises(Exception):  # pickle.loads will raise
                await self.middleware(self.context, self.mock_call_next)


class TestCacheMiddlewareCacheResponse:
    """Test the _cache_response method."""

    def setup_method(self):
        """Set up common test fixtures."""
        self.mock_backend = AsyncMock(spec=CacheBackend)
        self.mock_strategy = Mock(spec=CacheStrategy)
        self.mock_key_builder = Mock(spec=CacheKeyBuilder)
        self.mock_compression = Mock(spec=CacheCompressionStrategy)

        config = Mock(spec=CacheConfig)
        config.get_backend.return_value = self.mock_backend
        config.get_strategy.return_value = self.mock_strategy
        config.get_key_builder.return_value = self.mock_key_builder
        config.get_compression_strategy.return_value = self.mock_compression

        self.middleware = CacheMiddleware(config)

        # Create real request, response, and context
        self.request = create_test_request("GET", "https://example.com/api/test")
        self.response = create_test_response(
            status_code=200, content=b"response content"
        )
        self.context = create_test_context(request=self.request, response=self.response)

    async def test_cache_response_not_cacheable(self):
        """Test that non-cacheable responses are not cached."""
        self.mock_strategy.is_cacheable.return_value = False

        await self.middleware._cache_response(self.context, "test-key")

        self.mock_strategy.is_cacheable.assert_called_once_with(self.context)
        self.mock_backend.set.assert_not_called()

    async def test_cache_response_zero_ttl(self):
        """Test that responses with zero TTL are not cached."""
        self.mock_strategy.is_cacheable.return_value = True
        self.mock_strategy.get_cache_ttl.return_value = 0

        await self.middleware._cache_response(self.context, "test-key")

        self.mock_strategy.get_cache_ttl.assert_called_once_with(self.response)
        self.mock_backend.set.assert_not_called()

    async def test_cache_response_negative_ttl(self):
        """Test that responses with negative TTL are not cached."""
        self.mock_strategy.is_cacheable.return_value = True
        self.mock_strategy.get_cache_ttl.return_value = -1

        await self.middleware._cache_response(self.context, "test-key")

        self.mock_backend.set.assert_not_called()

    async def test_cache_response_success_without_compression(self):
        """Test successful response caching without compression."""
        self.mock_strategy.is_cacheable.return_value = True
        self.mock_strategy.get_cache_ttl.return_value = 3600
        self.middleware.compression = None

        with patch("rehttpx.cache.middleware.record_latency") as mock_record_latency:
            mock_record_latency.return_value.__aenter__ = AsyncMock()
            mock_record_latency.return_value.__aexit__ = AsyncMock()

            await self.middleware._cache_response(self.context, "test-key")

        # Verify backend.set was called with serialized response
        self.mock_backend.set.assert_called_once()
        call_args = self.mock_backend.set.call_args
        assert call_args[0][0] == "test-key"  # cache key
        assert call_args[0][2] == 3600  # TTL

        # Verify the serialized data
        serialized_data = call_args[0][1]
        deserialized = pickle.loads(serialized_data)
        assert deserialized.status_code == self.response.status_code
        assert deserialized.content == self.response.content

    async def test_cache_response_success_with_compression(self):
        """Test successful response caching with compression."""
        self.mock_strategy.is_cacheable.return_value = True
        self.mock_strategy.get_cache_ttl.return_value = 3600

        # Mock compression
        original_data = pickle.dumps(self.response)
        compressed_data = b"compressed_" + original_data[:10]  # Simulate compression
        self.mock_compression.compress.return_value = compressed_data

        with patch("rehttpx.cache.middleware.record_latency") as mock_record_latency:
            mock_record_latency.return_value.__aenter__ = AsyncMock()
            mock_record_latency.return_value.__aexit__ = AsyncMock()

            await self.middleware._cache_response(self.context, "test-key")

        # Verify compression was called
        self.mock_compression.compress.assert_called_once()

        # Verify backend.set was called with compressed data
        self.mock_backend.set.assert_called_once()
        call_args = self.mock_backend.set.call_args
        assert call_args[0][1] == compressed_data

    async def test_cache_response_compression_error(self):
        """Test handling of compression errors."""
        self.mock_strategy.is_cacheable.return_value = True
        self.mock_strategy.get_cache_ttl.return_value = 3600

        self.mock_compression.compress.side_effect = Exception("Compression failed")

        with patch("rehttpx.cache.middleware.record_latency") as mock_record_latency:
            with patch("rehttpx.cache.middleware.logger") as mock_logger:
                mock_record_latency.return_value.__aenter__ = AsyncMock()
                mock_record_latency.return_value.__aexit__ = AsyncMock()

                # Should not raise - errors are logged but not propagated
                await self.middleware._cache_response(self.context, "test-key")

                # Verify error was logged
                mock_logger.error.assert_called_once()

    async def test_cache_response_backend_error(self):
        """Test handling of backend storage errors."""
        self.mock_strategy.is_cacheable.return_value = True
        self.mock_strategy.get_cache_ttl.return_value = 3600
        self.middleware.compression = None

        self.mock_backend.set.side_effect = Exception("Backend error")

        with patch("rehttpx.cache.middleware.record_latency") as mock_record_latency:
            mock_record_latency.return_value.__aenter__ = AsyncMock()
            mock_record_latency.return_value.__aexit__ = AsyncMock()

            # Should not raise - errors should be logged but not propagated
            await self.middleware._cache_response(self.context, "test-key")

    async def test_cache_response_none_response(self):
        """Test caching when context has no response."""
        self.context.response = None
        self.mock_strategy.is_cacheable.return_value = True
        self.mock_strategy.get_cache_ttl.return_value = 3600

        await self.middleware._cache_response(self.context, "test-key")

        # Should handle gracefully - get_cache_ttl will be called with None
        self.mock_strategy.get_cache_ttl.assert_called_once_with(None)


class TestCacheMiddlewareIntegration:
    """Integration tests for the cache middleware."""

    async def test_full_cache_miss_and_store_flow(self):
        """Test complete flow: cache miss, call next, store response."""
        # Set up middleware
        mock_backend = AsyncMock(spec=CacheBackend)
        mock_strategy = Mock(spec=CacheStrategy)
        mock_key_builder = Mock(spec=CacheKeyBuilder)

        config = Mock(spec=CacheConfig)
        config.get_backend.return_value = mock_backend
        config.get_strategy.return_value = mock_strategy
        config.get_key_builder.return_value = mock_key_builder
        config.get_compression_strategy.return_value = None

        middleware = CacheMiddleware(config)

        # Set up context with real request
        request = create_test_request("GET", "https://example.com/api/test")
        context = create_test_context(request=request)

        # Set up mocks
        mock_strategy.is_cacheable.return_value = True
        mock_key_builder.return_value = "test-cache-key"
        mock_backend.get.return_value = None  # Cache miss
        mock_strategy.get_cache_ttl.return_value = 3600

        # Mock call_next to set response
        mock_response = create_test_response(status_code=200, content=b"fresh content")

        async def mock_call_next(ctx):
            ctx.response = mock_response
            return ctx

        with patch("rehttpx.cache.middleware.record_latency") as mock_record_latency:
            mock_record_latency.return_value.__aenter__ = AsyncMock()
            mock_record_latency.return_value.__aexit__ = AsyncMock()

            result = await middleware(context, mock_call_next)

        # Verify full flow
        assert result is context
        assert context.response is mock_response

        # Verify cache operations
        mock_backend.get.assert_called_once_with("test-cache-key")
        mock_backend.set.assert_called_once()

        # Verify response was stored
        set_call_args = mock_backend.set.call_args
        assert set_call_args[0][0] == "test-cache-key"
        assert set_call_args[0][2] == 3600

    async def test_full_cache_hit_flow(self):
        """Test complete flow: cache hit, return cached response."""
        # Set up middleware
        mock_backend = AsyncMock(spec=CacheBackend)
        mock_strategy = Mock(spec=CacheStrategy)
        mock_key_builder = Mock(spec=CacheKeyBuilder)

        config = Mock(spec=CacheConfig)
        config.get_backend.return_value = mock_backend
        config.get_strategy.return_value = mock_strategy
        config.get_key_builder.return_value = mock_key_builder
        config.get_compression_strategy.return_value = None

        middleware = CacheMiddleware(config)

        # Set up context with real request
        request = create_test_request("GET", "https://example.com/api/test")
        context = create_test_context(request=request)

        # Set up cached response
        cached_response = create_test_response(
            status_code=200, content=b"cached content"
        )

        # Set up mocks
        mock_strategy.is_cacheable.return_value = True
        mock_key_builder.return_value = "test-cache-key"
        mock_backend.get.return_value = pickle.dumps(cached_response)
        mock_strategy.should_revalidate.return_value = False

        mock_call_next = AsyncMock()

        with patch("rehttpx.cache.middleware.record_latency") as mock_record_latency:
            mock_record_latency.return_value.__aenter__ = AsyncMock()
            mock_record_latency.return_value.__aexit__ = AsyncMock()

            result = await middleware(context, mock_call_next)

        # Verify cache hit flow
        assert result is context
        assert context.response.status_code == cached_response.status_code
        assert context.response.content == cached_response.content

        # Verify next middleware was NOT called
        mock_call_next.assert_not_called()

        # Verify no storage operation
        mock_backend.set.assert_not_called()


class TestCacheMiddlewareTelemetry:
    """Test telemetry and metrics integration."""

    def setup_method(self):
        """Set up test fixtures."""
        self.middleware = self._create_middleware()
        self.context = self._create_context()

    def _create_middleware(self):
        """Create a middleware instance with mocked dependencies."""
        config = Mock(spec=CacheConfig)
        config.get_backend.return_value = AsyncMock(spec=CacheBackend)
        config.get_strategy.return_value = Mock(spec=CacheStrategy)
        config.get_key_builder.return_value = Mock(spec=CacheKeyBuilder)
        config.get_compression_strategy.return_value = None
        return CacheMiddleware(config)

    def _create_context(self):
        """Create a test context."""
        request = create_test_request("GET", "https://example.com/api/test")
        return create_test_context(request=request)

    @patch("rehttpx.cache.middleware.cache_hit_counter")
    @patch("rehttpx.cache.middleware.record_latency")
    async def test_cache_hit_metrics(self, mock_record_latency, mock_cache_hit_counter):
        """Test that cache hit metrics are recorded."""
        mock_record_latency.return_value.__aenter__ = AsyncMock()
        mock_record_latency.return_value.__aexit__ = AsyncMock()

        # Set up cache hit scenario
        self.middleware.strategy.is_cacheable.return_value = True
        self.middleware.key_builder.return_value = "test-key"

        cached_response = create_test_response(status_code=200, content=b"content")

        self.middleware.backend.get.return_value = pickle.dumps(cached_response)
        self.middleware.strategy.should_revalidate.return_value = False

        await self.middleware(self.context, AsyncMock())

        # Verify metrics were recorded
        mock_cache_hit_counter.add.assert_called_once_with(1)

    @patch("rehttpx.cache.middleware.cache_miss_counter")
    @patch("rehttpx.cache.middleware.record_latency")
    async def test_cache_miss_metrics(
        self, mock_record_latency, mock_cache_miss_counter
    ):
        """Test that cache miss metrics are recorded."""
        mock_record_latency.return_value.__aenter__ = AsyncMock()
        mock_record_latency.return_value.__aexit__ = AsyncMock()

        # Set up cache miss scenario
        self.middleware.strategy.is_cacheable.return_value = True
        self.middleware.key_builder.return_value = "test-key"
        self.middleware.backend.get.return_value = None  # Cache miss

        mock_call_next = AsyncMock()
        mock_call_next.return_value = self.context

        await self.middleware(self.context, mock_call_next)

        # Verify metrics were recorded
        mock_cache_miss_counter.add.assert_called_with(1, {"reason": "miss"})


class TestCacheMiddlewareLogging:
    """Test logging behavior."""

    def setup_method(self):
        """Set up test fixtures."""
        self.middleware = self._create_middleware()
        self.context = self._create_context()

    def _create_middleware(self):
        """Create a middleware instance with mocked dependencies."""
        config = Mock(spec=CacheConfig)
        config.get_backend.return_value = AsyncMock(spec=CacheBackend)
        config.get_strategy.return_value = Mock(spec=CacheStrategy)
        config.get_key_builder.return_value = Mock(spec=CacheKeyBuilder)
        config.get_compression_strategy.return_value = None
        return CacheMiddleware(config)

    def _create_context(self):
        """Create a test context."""
        request = create_test_request("GET", "https://example.com/api/test")
        return create_test_context(request=request)

    @patch("rehttpx.cache.middleware.logger")
    @patch("rehttpx.cache.middleware.record_latency")
    async def test_cache_hit_logging(self, mock_record_latency, mock_logger):
        """Test that cache hits are properly logged."""
        mock_record_latency.return_value.__aenter__ = AsyncMock()
        mock_record_latency.return_value.__aexit__ = AsyncMock()

        # Set up cache hit scenario
        self.middleware.strategy.is_cacheable.return_value = True
        self.middleware.key_builder.return_value = "test-key"

        cached_response = create_test_response(status_code=200, content=b"content")

        self.middleware.backend.get.return_value = pickle.dumps(cached_response)
        self.middleware.strategy.should_revalidate.return_value = False

        await self.middleware(self.context, AsyncMock())

        # Verify logging was called
        mock_logger.debug.assert_called()

        # Check log call details
        log_calls = mock_logger.debug.call_args_list
        cache_hit_log = None
        for call in log_calls:
            if call[0][0] == "Cache hit":
                cache_hit_log = call
                break

        assert cache_hit_log is not None
        log_extra = cache_hit_log[1]["extra"]
        assert log_extra["event"] == "cache_hit"
        assert log_extra["request_id"] == str(
            self.context.request.id
        )  # Real UUID from request
        assert log_extra["key"] == "test-key"
        assert log_extra["status_code"] == 200
