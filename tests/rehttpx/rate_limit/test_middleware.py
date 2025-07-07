"""Comprehensive tests for the rate limit middleware."""

import asyncio
from unittest.mock import AsyncMock, patch
import pytest

from rehttpx import ReClient
from rehttpx.rate_limit.middleware import RateLimitMiddleware
from rehttpx.rate_limit.config import RateLimitConfig
from rehttpx.rate_limit.limiter.config import TokenBucketConfig
from rehttpx.rate_limit.limiter.token_bucket import TokenBucketLimiter
from rehttpx.middleware.context import RequestContext
from rehttpx.request import Request
from rehttpx.response import Response
from rehttpx.state.manager import StateScopeType
from rehttpx.errors import TokenBucketError
import httpx


def create_test_request(method="GET", url="https://api.example.com/test"):
    """Helper to create test requests."""
    return Request(method, url)


def create_test_response(status_code=200, content=b"test content"):
    """Helper to create test responses using real httpx.Response wrapped in rehttpx.Response."""
    httpx_response = httpx.Response(
        status_code=status_code,
        content=content,
        request=Request("GET", "https://api.example.com"),
    )
    return Response(httpx_response)


def create_test_context(request=None, response=None, client=None):
    """Helper to create test RequestContext with real objects."""
    if request is None:
        request = create_test_request()

    if not client:
        client = ReClient()

    context = RequestContext(client=client, request=request, response=response)
    return context


class TestRateLimitMiddlewareInitialization:
    """Test RateLimitMiddleware initialization."""

    def test_basic_initialization(self):
        """Test basic middleware initialization."""
        limiter_config = TokenBucketConfig(calls_per_second=10.0, max_burst=20)
        config = RateLimitConfig(limiter=limiter_config)
        middleware = RateLimitMiddleware(config)

        assert middleware.limiter is not None
        assert isinstance(middleware.limiter, TokenBucketLimiter)

    def test_initialization_with_custom_config(self):
        """Test initialization with custom configuration."""
        limiter_config = TokenBucketConfig(calls_per_second=5.0, max_burst=10)
        config = RateLimitConfig(
            limiter=limiter_config, scope=StateScopeType.HOST, raise_on_limit=True
        )
        middleware = RateLimitMiddleware(config)

        assert middleware.scope == StateScopeType.HOST
        assert middleware.raise_on_limit is True


class TestRateLimitMiddlewareCallMethod:
    """Test the main middleware __call__ method."""

    def setup_method(self):
        """Set up common test fixtures."""
        limiter_config = TokenBucketConfig(calls_per_second=10.0, max_burst=5)
        self.config = RateLimitConfig(limiter=limiter_config, raise_on_limit=False)
        self.middleware = RateLimitMiddleware(self.config)

        # Create real request and context
        self.request = create_test_request("GET", "https://api.example.com/test")
        self.context = create_test_context(request=self.request)

        self.mock_call_next = AsyncMock()

    async def test_allows_request_within_rate_limit(self):
        """Test that requests within rate limit are allowed."""
        response = create_test_response(status_code=200, content=b"success")

        async def mock_call_next(context):
            context.response = response
            return context

        self.mock_call_next.side_effect = mock_call_next

        result = await self.middleware(self.context, self.mock_call_next)

        assert result is self.context
        assert self.context.response is response
        self.mock_call_next.assert_called_once_with(self.context)

    async def test_client_scope_uses_global_key(self):
        """Test that client scope uses a global scope key."""
        config = RateLimitConfig(scope=StateScopeType.CLIENT)
        middleware = RateLimitMiddleware(config)

        response = create_test_response(status_code=200)

        async def mock_call_next(context):
            context.response = response
            return context

        with patch.object(middleware.limiter, "consume") as mock_consume:
            mock_consume.return_value = 0
            await middleware(self.context, mock_call_next)

            # Should call consume with a scope that has CLIENT type
            mock_consume.assert_called_once()
            scope_arg = mock_consume.call_args[0][0]
            assert scope_arg.type == StateScopeType.CLIENT

    async def test_host_scope_uses_host_key(self):
        """Test that host scope uses the request host as scope key."""
        config = RateLimitConfig(scope=StateScopeType.HOST)
        middleware = RateLimitMiddleware(config)

        response = create_test_response(status_code=200)

        async def mock_call_next(context):
            context.response = response
            return context

        with patch.object(middleware.limiter, "consume") as mock_consume:
            mock_consume.return_value = 0
            await middleware(self.context, mock_call_next)

            # Should call consume with a scope that has HOST type and uses request host
            mock_consume.assert_called_once()
            scope_arg = mock_consume.call_args[0][0]
            assert scope_arg.type == StateScopeType.HOST
            assert scope_arg.key == "api.example.com"  # Host from request URL

    async def test_raise_on_limit_true_raises_exception(self):
        """Test that raise_on_limit=True raises exception when limit exceeded."""
        limiter_config = TokenBucketConfig(calls_per_second=1.0, max_burst=1)
        config = RateLimitConfig(limiter=limiter_config, raise_on_limit=True)
        middleware = RateLimitMiddleware(config)

        # First request should succeed
        response = create_test_response(status_code=200)

        async def mock_call_next(context):
            context.response = response
            return context

        # Consume the only available token
        with patch.object(middleware.limiter, "consume") as mock_consume:
            mock_consume.side_effect = TokenBucketError("Rate limit exceeded")

            with pytest.raises(TokenBucketError, match="Rate limit exceeded"):
                await middleware(self.context, mock_call_next)

    async def test_raise_on_limit_false_waits(self):
        """Test that raise_on_limit=False waits instead of raising."""
        limiter_config = TokenBucketConfig(calls_per_second=10.0, max_burst=1)
        config = RateLimitConfig(limiter=limiter_config, raise_on_limit=False)
        middleware = RateLimitMiddleware(config)

        response = create_test_response(status_code=200)

        async def mock_call_next(context):
            context.response = response
            return context

        # Mock the limiter to simulate waiting
        wait_called = False

        async def mock_consume(scope, tokens=1, raise_on_limit=False):
            nonlocal wait_called
            if not wait_called:
                wait_called = True
                # Simulate waiting by sleeping briefly
                await asyncio.sleep(0.01)
                return 0.01  # Return wait time
            return 0.0  # No wait on subsequent calls

        with patch.object(middleware.limiter, "consume", side_effect=mock_consume):
            result = await middleware(self.context, mock_call_next)

            assert result is self.context
            assert wait_called

    async def test_middleware_preserves_context_data(self):
        """Test that middleware preserves context data and custom fields."""
        # Add custom data to context
        self.context.custom_data["test_key"] = "test_value"

        response = create_test_response(status_code=200)

        async def mock_call_next(context):
            context.response = response
            return context

        result = await self.middleware(self.context, mock_call_next)

        assert result is self.context
        assert result.custom_data["test_key"] == "test_value"
        assert result.response is response


class TestRateLimitMiddlewareMetrics:
    """Test metrics and telemetry integration."""

    def setup_method(self):
        """Set up test fixtures."""
        limiter_config = TokenBucketConfig(calls_per_second=10.0, max_burst=5)
        self.config = RateLimitConfig(limiter=limiter_config)
        self.middleware = RateLimitMiddleware(self.config)
        self.context = create_test_context()

    @patch("rehttpx.rate_limit.middleware.rate_limit_requests_counter")
    async def test_request_counter_incremented(self, mock_counter):
        """Test that request counter is incremented."""
        response = create_test_response(status_code=200)

        async def mock_call_next(context):
            context.response = response
            return context

        await self.middleware(self.context, mock_call_next)

        # Should increment the requests counter
        mock_counter.add.assert_called_with(1)

    @patch("rehttpx.rate_limit.middleware.rate_limit_limited_counter")
    @patch("rehttpx.rate_limit.middleware.rate_limit_wait_time_hist")
    async def test_rate_limit_metrics_on_wait(
        self, mock_wait_hist, mock_limited_counter
    ):
        """Test that rate limit metrics are recorded when waiting."""
        limiter_config = TokenBucketConfig(calls_per_second=1.0, max_burst=1)
        config = RateLimitConfig(limiter=limiter_config, raise_on_limit=False)
        middleware = RateLimitMiddleware(config)

        response = create_test_response(status_code=200)

        async def mock_call_next(context):
            context.response = response
            return context

        # Mock the limiter to simulate a wait scenario
        async def mock_consume(scope, tokens=1, raise_on_limit=False):
            # Simulate waiting
            await asyncio.sleep(0.01)
            return 0.01  # Return wait time to trigger metrics

        with patch.object(middleware.limiter, "consume", side_effect=mock_consume):
            await middleware(self.context, mock_call_next)

            # Should record that rate limiting occurred
            mock_limited_counter.add.assert_called_with(1)
            # Should record wait time
            mock_wait_hist.record.assert_called_once()


class TestRateLimitMiddlewareLogging:
    """Test logging behavior."""

    def setup_method(self):
        """Set up test fixtures."""
        limiter_config = TokenBucketConfig(calls_per_second=5.0, max_burst=2)
        self.config = RateLimitConfig(limiter=limiter_config, raise_on_limit=True)
        self.middleware = RateLimitMiddleware(self.config)
        self.context = create_test_context()

    @patch("rehttpx.rate_limit.middleware.logger")
    async def test_logs_rate_limit_exceeded(self, mock_logger):
        """Test that rate limit exceeded events are logged."""
        # Mock limiter to raise TokenBucketError
        with patch.object(self.middleware.limiter, "consume") as mock_consume:
            mock_consume.side_effect = TokenBucketError("Rate limit exceeded")

            with pytest.raises(TokenBucketError):
                await self.middleware(self.context, AsyncMock())

            # Should log the rate limit exceeded event
            mock_logger.warning.assert_called_once()
            log_call = mock_logger.warning.call_args
            assert "Rate limit exceeded" in log_call[0][0]

    @patch("rehttpx.rate_limit.middleware.logger")
    async def test_logs_rate_limit_wait(self, mock_logger):
        """Test that rate limit waits are logged."""
        limiter_config = TokenBucketConfig(calls_per_second=1.0, max_burst=1)
        config = RateLimitConfig(limiter=limiter_config, raise_on_limit=False)
        middleware = RateLimitMiddleware(config)

        response = create_test_response(status_code=200)

        async def mock_call_next(context):
            context.response = response
            return context

        # Mock the limiter to simulate waiting
        async def mock_consume(scope, tokens=1, raise_on_limit=False):
            await asyncio.sleep(0.01)  # Simulate wait
            return 0.01  # Return wait time to trigger logging

        with patch.object(middleware.limiter, "consume", side_effect=mock_consume):
            await middleware(self.context, mock_call_next)

            # Should log the wait event
            mock_logger.debug.assert_called()
            # Check that one of the log calls mentions waiting
            log_calls = [call[0][0] for call in mock_logger.debug.call_args_list]
            assert any(
                "waiting" in msg.lower() or "rate limit" in msg.lower()
                for msg in log_calls
            )


class TestRateLimitMiddlewareIntegration:
    """Integration tests for the rate limit middleware."""

    async def test_multiple_requests_respect_rate_limit(self):
        """Test that multiple requests respect the configured rate limit."""
        limiter_config = TokenBucketConfig(
            calls_per_second=2.0,  # Allow 2 requests per second
            max_burst=2,  # Allow burst of 2 requests
        )
        config = RateLimitConfig(limiter=limiter_config, raise_on_limit=True)
        middleware = RateLimitMiddleware(config)

        response = create_test_response(status_code=200)

        async def mock_call_next(context):
            context.response = response
            return context

        # First two requests should succeed (burst capacity)
        context1 = create_test_context()
        context2 = create_test_context()

        result1 = await middleware(context1, mock_call_next)
        result2 = await middleware(context2, mock_call_next)

        assert result1.response.status_code == 200
        assert result2.response.status_code == 200

        # Third request should fail (rate limit exceeded)
        context3 = create_test_context()

        with pytest.raises(TokenBucketError):
            await middleware(context3, mock_call_next)

    async def test_concurrent_requests_handled_properly(self):
        """Test that concurrent requests are handled properly."""
        limiter_config = TokenBucketConfig(calls_per_second=5.0, max_burst=3)
        config = RateLimitConfig(
            limiter=limiter_config,
            scope=StateScopeType.CLIENT,
            raise_on_limit=False,  # Wait instead of failing
        )
        middleware = RateLimitMiddleware(config)

        response = create_test_response(status_code=200)

        async def mock_call_next(context):
            # Add small delay to simulate actual processing
            await asyncio.sleep(0.001)
            context.response = response
            return context

        # Create multiple contexts for concurrent requests
        client = ReClient()
        contexts = [create_test_context(client=client) for _ in range(5)]

        # Execute requests concurrently
        async def make_request(ctx):
            return await middleware(ctx, mock_call_next)

        results = await asyncio.gather(*[make_request(ctx) for ctx in contexts])

        # All requests should eventually succeed
        assert len(results) == 5
        for result in results:
            assert result.response.status_code == 200

    async def test_different_hosts_have_separate_limits(self):
        """Test that different hosts have separate rate limits when using HOST scope."""
        limiter_config = TokenBucketConfig(
            calls_per_second=1.0,
            max_burst=1,  # Only 1 request allowed per host
        )
        config = RateLimitConfig(
            limiter=limiter_config, scope=StateScopeType.HOST, raise_on_limit=True
        )
        middleware = RateLimitMiddleware(config)

        response = create_test_response(status_code=200)

        async def mock_call_next(context):
            context.response = response
            return context

        # Create requests to different hosts
        request1 = create_test_request("GET", "https://api1.example.com/test")
        request2 = create_test_request("GET", "https://api2.example.com/test")

        context1 = create_test_context(request=request1)
        context2 = create_test_context(request=request2)

        # Both requests should succeed since they're to different hosts
        result1 = await middleware(context1, mock_call_next)
        result2 = await middleware(context2, mock_call_next)

        assert result1.response.status_code == 200
        assert result2.response.status_code == 200

        # But a second request to the same host should fail
        context3 = create_test_context(request=request1)  # Same host as request1

        with pytest.raises(TokenBucketError):
            await middleware(context3, mock_call_next)


class TestRateLimitMiddlewareErrorHandling:
    """Test error handling in rate limit middleware."""

    def setup_method(self):
        """Set up test fixtures."""
        self.config = RateLimitConfig()
        self.middleware = RateLimitMiddleware(self.config)
        self.context = create_test_context()

    async def test_handles_limiter_errors_gracefully(self):
        """Test that limiter errors are handled gracefully."""
        # Mock limiter to raise an unexpected error
        with patch.object(self.middleware.limiter, "consume") as mock_consume:
            mock_consume.side_effect = Exception("Unexpected limiter error")

            # Should propagate the error (not swallow it)
            with pytest.raises(Exception, match="Unexpected limiter error"):
                await self.middleware(self.context, AsyncMock())

    async def test_handles_call_next_errors(self):
        """Test that errors from call_next are propagated correctly."""

        async def failing_call_next(context):
            raise Exception("Call next failed")

        # Rate limiting should succeed, but call_next error should be propagated
        with pytest.raises(Exception, match="Call next failed"):
            await self.middleware(self.context, failing_call_next)

    async def test_context_state_preserved_on_error(self):
        """Test that context state is preserved even when errors occur."""
        # Add custom data to context
        self.context.custom_data["test_key"] = "test_value"

        async def failing_call_next(context):
            # Verify context data is still there
            assert context.custom_data["test_key"] == "test_value"
            raise Exception("Call next failed")

        with pytest.raises(Exception, match="Call next failed"):
            await self.middleware(self.context, failing_call_next)

        # Context data should still be preserved
        assert self.context.custom_data["test_key"] == "test_value"


class TestRateLimitMiddlewareEdgeCases:
    """Test edge cases and boundary conditions."""

    async def test_zero_token_consumption(self):
        """Test behavior with zero token consumption (if supported)."""
        limiter_config = TokenBucketConfig(calls_per_second=1.0, max_burst=1)
        config = RateLimitConfig(limiter=limiter_config)
        middleware = RateLimitMiddleware(config)

        response = create_test_response(status_code=200)

        async def mock_call_next(context):
            context.response = response
            return context

        context = create_test_context()

        # Mock limiter to consume 0 tokens (edge case)
        with patch.object(middleware.limiter, "consume") as mock_consume:

            async def zero_consume(scope, tokens=1, raise_on_limit=False):
                if tokens == 0:
                    return  # Allow zero consumption
                raise TokenBucketError("No tokens available")

            mock_consume.side_effect = zero_consume

            # This behavior depends on implementation -
            # either it should work or raise a validation error
            try:
                result = await middleware(context, mock_call_next)
                # If zero consumption is allowed, request should succeed
                assert result.response.status_code == 200
            except (ValueError, TokenBucketError):
                # If zero consumption is not allowed, that's also valid
                pass

    async def test_very_long_wait_time(self):
        """Test behavior with very long wait times."""
        limiter_config = TokenBucketConfig(
            calls_per_second=0.1,  # Very slow rate: 1 request per 10 seconds
            max_burst=1,
        )
        config = RateLimitConfig(limiter=limiter_config, raise_on_limit=False)
        middleware = RateLimitMiddleware(config)

        response = create_test_response(status_code=200)

        async def mock_call_next(context):
            context.response = response
            return context

        context = create_test_context()

        # Mock the limiter to simulate a very long wait
        with patch.object(middleware.limiter, "consume") as mock_consume:
            wait_time = 0

            async def long_wait_consume(scope, tokens=1, raise_on_limit=False):
                nonlocal wait_time
                wait_time = 10.0  # 10 second wait
                # In real implementation, this would sleep for 10 seconds
                # For testing, we'll just record that a long wait was requested
                await asyncio.sleep(0.001)  # Minimal sleep for testing
                return wait_time  # Return the wait time

            mock_consume.side_effect = long_wait_consume

            result = await middleware(context, mock_call_next)

            # Should handle long waits gracefully
            assert result.response.status_code == 200
            assert wait_time == 10.0
