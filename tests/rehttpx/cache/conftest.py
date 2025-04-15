"""
Test fixtures for cache tests.
"""

import pytest
from unittest.mock import AsyncMock

from rehttpx.cache.backend import CacheBackend
from rehttpx.cache.middleware import CacheMiddleware
from rehttpx.cache.strategy import DefaultCacheStrategy
from rehttpx.config import ClientConfig
from rehttpx import CacheConfig
from rehttpx.client import Request, Response
from rehttpx.middleware.context import RequestContext
from pydantic import HttpUrl


@pytest.fixture
def mock_cache_backend():
    """Mock cache backend."""
    return AsyncMock(spec=CacheBackend)


@pytest.fixture
def default_cache_config():
    """Default cache configuration."""
    return CacheConfig(
        default_ttl=300,
    )


@pytest.fixture
def mock_strategy():
    """Mock cache strategy."""
    strategy = AsyncMock(spec=DefaultCacheStrategy)

    # Configure default behaviors
    strategy.is_cacheable.return_value = True
    strategy.get_cache_ttl.return_value = 300
    strategy.should_revalidate.return_value = False

    return strategy


@pytest.fixture
def cache_middleware(default_cache_config, mock_cache_backend, mock_strategy):
    """Cache middleware instance with mocked components."""
    default_cache_config.backend = mock_cache_backend
    default_cache_config.strategy = mock_strategy
    return CacheMiddleware(default_cache_config)


@pytest.fixture
def mock_response():
    """Mock HTTP response."""
    return Response(
        status_code=200,
        content=b"test data",
        request=Request(method="GET", url=HttpUrl("http://test.com/")),
    )


@pytest.fixture
def default_client_config():
    """Default client configuration."""
    return ClientConfig(base_url=HttpUrl("http://test.com/"))


@pytest.fixture
def mock_context(default_client_config):
    """Mock request context."""
    return RequestContext(
        request=Request(method="GET", url=HttpUrl("http://test.com/")),
        config=default_client_config,
    )


@pytest.fixture
def call_next_mock():
    """Mock call_next function."""

    async def async_mock(context):
        return context

    return AsyncMock(side_effect=async_mock)


@pytest.fixture
def mock_metrics_collector():
    """Mock metrics collector."""
    metrics_collector = AsyncMock()
    metrics_collector.record_middleware_metric = AsyncMock()
    return metrics_collector
