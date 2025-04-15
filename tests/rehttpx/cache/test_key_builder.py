"""
Tests for the cache key builder implementation.

This module contains tests for the cache key builder protocol and implementations.
"""

from rehttpx.client import Request
from rehttpx.cache.key_builder import (
    CacheKeyBuilder,
    DefaultCacheKeyBuilder,
    KeyBuilderConfig,
)
from pydantic import HttpUrl


class SimpleCustomKeyBuilder:
    """Simple implementation of the CacheKeyBuilder protocol."""

    def __call__(self, request: Request) -> str:
        """Generate a very simple cache key from method + URL."""
        return f"{request.method}:{request.url}"


class TestDefaultCacheKeyBuilder:
    """Tests for the DefaultCacheKeyBuilder implementation."""

    def test_basic_key_generation(self):
        """Test basic key generation with default settings."""
        builder = DefaultCacheKeyBuilder()
        request = Request(
            method="GET",
            url=HttpUrl("http://test.com/resource"),
            headers={"Accept": "application/json"},
        )

        key = builder(request)

        # Same request should generate same key
        request2 = Request(method="GET", url=HttpUrl("http://test.com/resource"))
        key2 = builder(request2)
        assert key == key2

        # Test custom config
        config = KeyBuilderConfig(include_headers=True)
        builder_with_config = DefaultCacheKeyBuilder(config)
        key3 = builder_with_config(request)

        # Same request but different config should produce different key
        assert key != key3

    def test_query_parameter_handling(self):
        """Test generation with query parameters."""
        # Create a builder that normalizes queries (default)
        normalize_config = KeyBuilderConfig(normalize_query=True)
        normalizing_builder = DefaultCacheKeyBuilder(normalize_config)

        # Create a builder that doesn't normalize
        no_normalize_config = KeyBuilderConfig(normalize_query=False)
        non_normalizing_builder = DefaultCacheKeyBuilder(no_normalize_config)

        # Test with explicit parameters instead of URL query parameters
        request1 = Request(
            method="GET",
            url=HttpUrl("http://test.com/resource"),
            params={"a": "1", "b": "2"},
        )
        request2 = Request(
            method="GET",
            url=HttpUrl("http://test.com/resource"),
            params={"b": "2", "a": "1"},
        )

        # With normalization, the order shouldn't matter
        key1 = normalizing_builder(request1)
        key2 = normalizing_builder(request2)
        assert key1 == key2

        # Without normalization, order matters
        key3 = non_normalizing_builder(request1)
        key4 = non_normalizing_builder(request2)
        assert key3 != key4

        # Additional test to verify URL query param behavior
        url_req1 = Request(
            method="GET", url=HttpUrl("http://test.com/resource?a=1&b=2")
        )
        url_req2 = Request(
            method="GET", url=HttpUrl("http://test.com/resource?b=2&a=1")
        )

        # These keys should also be normalized correctly with the normalizing builder
        url_key1 = normalizing_builder(url_req1)
        url_key2 = normalizing_builder(url_req2)

        # With normalization, the order shouldn't matter for URL query params either
        assert url_key1 == url_key2

    def test_header_inclusion(self):
        """Test inclusion of headers in the cache key."""
        # Create builders with different header configurations
        no_headers_config = KeyBuilderConfig(include_headers=False)
        no_headers_builder = DefaultCacheKeyBuilder(no_headers_config)

        all_headers_config = KeyBuilderConfig(include_headers=True)
        all_headers_builder = DefaultCacheKeyBuilder(all_headers_config)

        specific_headers_config = KeyBuilderConfig(
            include_headers=True, cache_headers=["Accept"]
        )
        specific_headers_builder = DefaultCacheKeyBuilder(specific_headers_config)

        # Create requests with different headers
        request1 = Request(
            method="GET",
            url=HttpUrl("http://test.com/resource"),
            headers={"User-Agent": "test1", "Accept": "application/json"},
        )

        request2 = Request(
            method="GET",
            url=HttpUrl("http://test.com/resource"),
            headers={"User-Agent": "test2", "Accept": "application/json"},
        )

        # Without headers, keys should be the same
        key1 = no_headers_builder(request1)
        key2 = no_headers_builder(request2)
        assert key1 == key2

        # With all headers, keys should be different
        key3 = all_headers_builder(request1)
        key4 = all_headers_builder(request2)
        assert key3 != key4

        # With specific headers that are the same, keys should be the same
        key5 = specific_headers_builder(request1)
        key6 = specific_headers_builder(request2)
        assert key5 == key6

    def test_body_handling(self):
        """Test handling of request bodies in cache keys."""
        # Create builders with different body inclusion configurations
        include_body_config = KeyBuilderConfig(include_body=True)
        include_body_builder = DefaultCacheKeyBuilder(include_body_config)

        exclude_body_config = KeyBuilderConfig(include_body=False)
        exclude_body_builder = DefaultCacheKeyBuilder(exclude_body_config)

        # Create requests with different bodies
        request1 = Request(
            method="POST", url=HttpUrl("http://test.com/resource"), content="body1"
        )

        request2 = Request(
            method="POST", url=HttpUrl("http://test.com/resource"), content="body2"
        )

        # With body inclusion (default), different bodies should produce different keys
        key1 = include_body_builder(request1)
        key2 = include_body_builder(request2)
        assert key1 != key2

        # Without body inclusion, same URL should produce same key regardless of body
        key3 = exclude_body_builder(request1)
        key4 = exclude_body_builder(request2)
        assert key3 == key4

        # Binary bodies should work too
        request3 = Request(
            method="POST",
            url=HttpUrl("http://test.com/resource"),
            content=b"binary data",
        )
        key5 = include_body_builder(request3)
        assert isinstance(key5, str)
        assert len(key5) == 32


class TestCustomKeyBuilder:
    """Tests for custom key builder implementations."""

    def test_simple_custom_builder(self):
        """Test a simple custom key builder."""
        builder = SimpleCustomKeyBuilder()
        request = Request(method="GET", url=HttpUrl("http://test.com/resource"))

        key = builder(request)
        assert key == "GET:http://test.com/resource"

    def test_protocol_compatibility(self):
        """Test that our custom builder is compatible with the protocol."""
        builder = SimpleCustomKeyBuilder()
        assert isinstance(builder, CacheKeyBuilder)

    def test_config_usage(self):
        """Test that key builder config is properly used."""
        # Create a test for the KeyBuilderConfig class directly
        config1 = KeyBuilderConfig(include_headers=True)
        config2 = KeyBuilderConfig(include_headers=True, cache_headers=["User-Agent"])

        # Make sure cache_headers is properly normalized to lowercase
        assert config2.cache_headers == ["user-agent"]

        # Test that different configs produce different keys
        builder1 = DefaultCacheKeyBuilder(config1)
        builder2 = DefaultCacheKeyBuilder(config2)

        request = Request(
            method="GET",
            url=HttpUrl("http://test.com/resource"),
            headers={"User-Agent": "test", "Accept": "application/json"},
        )

        key1 = builder1(request)
        key2 = builder2(request)

        # Different configs should produce different keys
        assert key1 != key2
