"""
Tests for the cache strategy implementation.

This module contains tests for the caching strategy protocol and its implementations.
"""

from rehttpx import Client
from rehttpx.cache.strategy.config import CacheStrategyConfig
from rehttpx.client import Request, Response
from rehttpx.middleware.context import RequestContext
from rehttpx.config import ClientConfig
from rehttpx.cache.strategy import DefaultCacheStrategy
from pydantic import HttpUrl


class TestDefaultCacheStrategy:
    """Tests for the DefaultCacheStrategy implementation."""

    def test_is_cacheable_method_check(self):
        """Test method-based cacheability."""
        config = CacheStrategyConfig()
        strategy = DefaultCacheStrategy(config)
        client_config = ClientConfig(base_url=HttpUrl("http://test.com"))
        client = Client(config=client_config)

        # Test GET method (cacheable)
        get_request = Request(method="GET", url=HttpUrl("http://test.com/resource"))
        get_context = RequestContext(
            request=get_request, config=client_config, client=client
        )
        assert strategy.is_cacheable(get_context) is True

        # Test POST method (not cacheable)
        post_request = Request(method="POST", url=HttpUrl("http://test.com/resource"))
        post_context = RequestContext(
            request=post_request, config=client_config, client=client
        )
        assert strategy.is_cacheable(post_context) is False

    def test_is_cacheable_excluded_paths(self):
        """Test excluded paths check."""
        config = CacheStrategyConfig(excluded_paths=["/api/users/*", "/metrics"])
        strategy = DefaultCacheStrategy(config)
        client_config = ClientConfig(base_url=HttpUrl("http://test.com"))
        client = Client(config=client_config)

        # Test excluded path
        excluded_request = Request(
            method="GET", url=HttpUrl("http://test.com/api/users/123")
        )
        excluded_context = RequestContext(
            request=excluded_request,
            config=client_config,
            client=client,
        )
        assert strategy.is_cacheable(excluded_context) is False

        # Test non-excluded path
        included_request = Request(
            method="GET", url=HttpUrl("http://test.com/api/products")
        )
        included_context = RequestContext(
            request=included_request,
            config=client_config,
            client=client,
        )
        assert strategy.is_cacheable(included_context) is True

    def test_is_cacheable_auth_header(self):
        """Test Authorization header check."""
        config = CacheStrategyConfig()
        strategy = DefaultCacheStrategy(config)
        client_config = ClientConfig(base_url=HttpUrl("http://test.com"))
        client = Client(config=client_config)

        # Test request with Authorization header
        auth_request = Request(
            method="GET",
            url=HttpUrl("http://test.com/resource"),
            headers={"Authorization": "Bearer token"},
        )
        auth_context = RequestContext(
            request=auth_request, config=client_config, client=client
        )
        assert strategy.is_cacheable(auth_context) is False

    def test_is_cacheable_status_code(self):
        """Test status code checking."""
        config = CacheStrategyConfig()
        strategy = DefaultCacheStrategy(config)
        client_config = ClientConfig(base_url=HttpUrl("http://test.com"))
        client = Client(config=client_config)

        # Test 304 Not Modified (not cacheable)
        request = Request(method="GET", url=HttpUrl("http://test.com/resource"))
        not_modified_response = Response(status_code=304, content=b"", request=request)
        not_modified_context = RequestContext(
            request=request,
            response=not_modified_response,
            config=client_config,
            client=client,
        )
        assert strategy.is_cacheable(not_modified_context) is False

        # Test 200 OK (cacheable)
        ok_response = Response(status_code=200, content=b"data", request=request)
        ok_context = RequestContext(
            request=request,
            response=ok_response,
            config=client_config,
            client=client,
        )
        assert strategy.is_cacheable(ok_context) is True

        # Test 404 Not Found (cacheable by default)
        not_found_response = Response(
            status_code=404, content=b"not found", request=request
        )
        not_found_context = RequestContext(
            request=request,
            response=not_found_response,
            config=client_config,
            client=client,
        )
        assert strategy.is_cacheable(not_found_context) is True

        # Test 500 Server Error (not cacheable by default)
        server_error_response = Response(
            status_code=500, content=b"error", request=request
        )
        server_error_context = RequestContext(
            request=request,
            response=server_error_response,
            config=client_config,
            client=client,
        )
        assert strategy.is_cacheable(server_error_context) is False

        # Test with cache_non_success_responses=True
        config_cache_all = CacheStrategyConfig(cache_non_success_responses=True)
        strategy_cache_all = DefaultCacheStrategy(config_cache_all)
        assert strategy_cache_all.is_cacheable(server_error_context) is True

    def test_get_cache_ttl(self):
        """Test TTL calculation."""
        config = CacheStrategyConfig(default_ttl=600)
        strategy = DefaultCacheStrategy(config)

        # Create test response
        request = Request(method="GET", url=HttpUrl("http://test.com/resource"))
        response = Response(
            status_code=200,
            content=b"data",
            headers={"Cache-Control": "max-age=60"},
            request=request,
        )

        # Should use default TTL regardless of headers
        assert strategy.get_cache_ttl(response) == 600

    def test_should_revalidate(self):
        """Test revalidation logic."""
        strategy = DefaultCacheStrategy()

        # Create request and response
        request = Request(method="GET", url=HttpUrl("http://test.com/resource"))
        response = Response(
            status_code=200,
            content=b"data",
            headers={"Cache-Control": "no-cache"},
            request=request,
        )

        # Our simple strategy never requires revalidation
        assert strategy.should_revalidate(request, response) is False
