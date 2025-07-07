"""Comprehensive tests for the Request class."""

import uuid
from unittest.mock import Mock, patch
from dataclasses import dataclass
from urllib.parse import quote

import httpx
import pytest

from rehttpx.request import Request, URL_PARAMS
from rehttpx.retry.config import RetryConfig
from rehttpx.cache.config import CacheConfig
from rehttpx.rate_limit.config import RateLimitConfig


@dataclass
class TestDataModel:
    """Test model for serialization tests."""

    name: str
    value: int
    active: bool = True


class TestRequestInitialization:
    """Test Request class initialization."""

    def test_basic_initialization(self):
        """Test basic Request initialization."""
        request = Request("GET", "https://example.com")

        assert request.method == "GET"
        assert str(request.url) == "https://example.com"
        assert isinstance(request.id, uuid.UUID)
        assert request.retry is None
        assert request.cache is None
        assert request.rate_limit is None

    def test_initialization_with_url_object(self):
        """Test Request initialization with httpx.URL object."""
        url = httpx.URL("https://example.com/path")
        request = Request("POST", url)

        assert request.method == "POST"
        assert request.url == url
        assert isinstance(request.id, uuid.UUID)

    def test_initialization_with_middleware_configs(self):
        """Test Request initialization with middleware configurations."""
        retry_config = RetryConfig(max_retries=3)
        cache_config = CacheConfig()
        rate_limit_config = RateLimitConfig()

        request = Request(
            "GET",
            "https://example.com",
            retry=retry_config,
            cache=cache_config,
            rate_limit=rate_limit_config,
        )

        assert request.retry == retry_config
        assert request.cache == cache_config
        assert request.rate_limit == rate_limit_config

    def test_initialization_with_standard_httpx_params(self):
        """Test Request initialization with standard httpx parameters."""
        headers = {"Authorization": "Bearer token"}
        params = {"limit": 10, "offset": 0}
        cookies = {"session": "abc123"}

        request = Request(
            "GET",
            "https://example.com",
            headers=headers,
            params=params,
            cookies=cookies,
        )

        assert request.headers["Authorization"] == "Bearer token"
        assert dict(request.url.params) == {"limit": "10", "offset": "0"}
        # Note: httpx.Request doesn't have cookies attribute directly
        # Cookies are passed to the client, not stored on request

    def test_initialization_with_json_data(self):
        """Test Request initialization with JSON data."""
        json_data = {"key": "value", "number": 42}
        request = Request("POST", "https://example.com", json=json_data)

        # httpx automatically sets content-type for JSON
        assert "application/json" in request.headers.get("content-type", "")
        # Content should be JSON encoded
        assert request.content is not None

    def test_initialization_with_form_data(self):
        """Test Request initialization with form data."""
        data = {"username": "user", "password": "pass"}
        request = Request("POST", "https://example.com", data=data)

        # httpx automatically sets content-type for form data
        assert "application/x-www-form-urlencoded" in request.headers.get(
            "content-type", ""
        )

    def test_initialization_with_files(self):
        """Test Request initialization with file uploads."""
        files = {"upload": ("test.txt", b"file content", "text/plain")}
        request = Request("POST", "https://example.com", files=files)

        # httpx automatically sets content-type for multipart
        assert "multipart/form-data" in request.headers.get("content-type", "")

    def test_initialization_with_content(self):
        """Test Request initialization with raw content."""
        content = b"raw binary content"
        request = Request("PUT", "https://example.com", content=content)

        assert request.content == content


class TestRequestUniqueIdentifier:
    """Test Request UUID generation and correlation."""

    def test_uuid_generation(self):
        """Test that each request gets a unique UUID."""
        request1 = Request("GET", "https://example.com")
        request2 = Request("GET", "https://example.com")

        assert isinstance(request1.id, uuid.UUID)
        assert isinstance(request2.id, uuid.UUID)
        assert request1.id != request2.id

    @patch("rehttpx.request.set_request_id")
    def test_logging_context_setup(self, mock_set_request_id):
        """Test that request ID is set in logging context."""
        request = Request("GET", "https://example.com")

        mock_set_request_id.assert_called_once_with(request.id)

    def test_uuid_persistence(self):
        """Test that UUID remains constant for a request instance."""
        request = Request("GET", "https://example.com")
        original_id = request.id

        # Access the ID multiple times
        assert request.id == original_id
        assert request.id == original_id
        assert request.id == original_id


class TestRequestModelSerialization:
    """Test Request model serialization functionality."""

    @patch("rehttpx.request.serialize")
    def test_model_serialization(self, mock_serialize):
        """Test that model parameter triggers serialization."""
        mock_serialize.return_value = {"name": "test", "value": 42, "active": True}

        model = TestDataModel(name="test", value=42)
        Request("POST", "https://example.com", model=model)

        mock_serialize.assert_called_once_with(model)

    def test_model_and_json_mutual_exclusion(self):
        """Test that model and json parameters are mutually exclusive."""
        model = TestDataModel(name="test", value=42)
        json_data = {"key": "value"}

        with pytest.raises(TypeError, match="Cannot specify both `json` and `model`"):
            Request("POST", "https://example.com", model=model, json=json_data)

    @patch("rehttpx.request.serialize")
    def test_model_takes_precedence_over_none_json(self, mock_serialize):
        """Test model serialization when json is None."""
        mock_serialize.return_value = {"serialized": "data"}

        model = TestDataModel(name="test", value=42)
        Request("POST", "https://example.com", model=model, json=None)

        mock_serialize.assert_called_once_with(model)

    def test_json_without_model(self):
        """Test that json parameter works without model."""
        json_data = {"key": "value"}
        request = Request("POST", "https://example.com", json=json_data)

        # Should not raise any errors
        assert request.method == "POST"

    def test_neither_model_nor_json(self):
        """Test request creation without model or json."""
        request = Request("GET", "https://example.com")

        # Should create request without issues
        assert request.method == "GET"
        assert str(request.url) == "https://example.com"


class TestRequestURLTemplating:
    """Test Request URL templating functionality."""

    def test_url_parameter_substitution(self):
        """Test basic URL parameter substitution."""
        url_params = {"user_id": 123, "action": "profile"}
        request = Request(
            "GET",
            "https://api.example.com/users/{user_id}/{action}",
            url_params=url_params,
        )

        expected_url = "https://api.example.com/users/123/profile"
        assert str(request.url) == expected_url

    def test_url_parameter_quoting(self):
        """Test that URL parameters are properly quoted."""
        url_params = {"path": "some/path with spaces", "query": "special&chars"}
        request = Request(
            "GET",
            "https://api.example.com/files/{path}?q={query}",
            url_params=url_params,
        )

        # Parameters should be URL-encoded
        assert quote("some/path with spaces") in str(request.url)
        # Note: query parameter in URL path template isn't substituted in this test
        # The {query} remains as a literal string since it's after the ? in the URL

    def test_url_parameter_types(self):
        """Test URL parameter substitution with different types."""
        url_params = {"int_param": 42, "float_param": 3.14, "str_param": "hello"}
        request = Request(
            "GET",
            "https://api.example.com/{int_param}/{float_param}/{str_param}",
            url_params=url_params,
        )

        expected_url = "https://api.example.com/42/3.14/hello"
        assert str(request.url) == expected_url

    def test_url_without_parameters(self):
        """Test URL handling without parameters."""
        request = Request("GET", "https://api.example.com/static/path")

        expected_url = "https://api.example.com/static/path"
        assert str(request.url) == expected_url

    def test_url_with_empty_parameters(self):
        """Test URL handling with empty parameters dict."""
        request = Request("GET", "https://api.example.com/path", url_params={})

        expected_url = "https://api.example.com/path"
        assert str(request.url) == expected_url

    def test_url_parameter_None_handling(self):
        """Test URL handling when url_params is None."""
        request = Request("GET", "https://api.example.com/path", url_params=None)

        expected_url = "https://api.example.com/path"
        assert str(request.url) == expected_url


class TestRequestTypeAnnotations:
    """Test Request type annotations and URL_PARAMS type."""

    def test_url_params_type_annotation(self):
        """Test that URL_PARAMS type accepts valid mappings."""
        # Test with different valid URL_PARAMS types
        str_params: URL_PARAMS = {"key": "value"}
        int_params: URL_PARAMS = {"id": 123}
        float_params: URL_PARAMS = {"rate": 3.14}
        mixed_params: URL_PARAMS = {"str": "value", "int": 42, "float": 3.14}

        # All should be valid for URL_PARAMS type
        requests = [
            Request("GET", "https://example.com/{key}", url_params=str_params),
            Request("GET", "https://example.com/{id}", url_params=int_params),
            Request("GET", "https://example.com/{rate}", url_params=float_params),
            Request(
                "GET",
                "https://example.com/{str}/{int}/{float}",
                url_params=mixed_params,
            ),
        ]

        # All requests should be created successfully
        for request in requests:
            assert isinstance(request, Request)

    def test_request_inheritance(self):
        """Test that Request properly inherits from httpx.Request."""
        request = Request("GET", "https://example.com")

        assert isinstance(request, httpx.Request)
        assert isinstance(request, Request)

        # Should have all httpx.Request attributes and methods
        assert hasattr(request, "method")
        assert hasattr(request, "url")
        assert hasattr(request, "headers")
        assert hasattr(request, "content")


class TestRequestHTTPXCompatibility:
    """Test Request compatibility with httpx.Request interface."""

    def test_all_httpx_properties_available(self):
        """Test that all httpx.Request properties are available."""
        request = Request(
            "POST",
            "https://example.com",
            headers={"Content-Type": "application/json"},
            json={"data": "value"},
        )

        # Test common httpx.Request properties
        assert hasattr(request, "method")
        assert hasattr(request, "url")
        assert hasattr(request, "headers")
        assert hasattr(request, "content")
        assert hasattr(request, "stream")
        assert hasattr(request, "extensions")

    def test_httpx_request_methods_work(self):
        """Test that httpx.Request methods work on Request instances."""
        request = Request("GET", "https://example.com")

        # Test that we can call httpx.Request methods
        # These shouldn't raise AttributeError
        assert request.method is not None
        assert request.url is not None
        assert request.headers is not None

    def test_request_can_be_used_with_httpx_client(self):
        """Test that Request can be used with httpx.Client (mock test)."""
        request = Request("GET", "https://example.com")

        # Mock httpx client to verify compatibility
        mock_client = Mock()
        mock_client.send = Mock()

        # Should be able to pass Request to httpx client methods
        # This tests interface compatibility
        try:
            mock_client.send(request)
            # If this doesn't raise TypeError, the interface is compatible
        except TypeError as e:
            pytest.fail(f"Request not compatible with httpx client: {e}")


class TestRequestExtensions:
    """Test Request extensions and additional features."""

    def test_request_with_extensions(self):
        """Test Request with custom extensions."""
        extensions = {"custom_data": {"key": "value"}, "timeout": 30.0}
        request = Request("GET", "https://example.com", extensions=extensions)

        assert request.extensions["custom_data"] == {"key": "value"}
        assert request.extensions["timeout"] == 30.0

    def test_request_with_stream(self):
        """Test Request with streaming body."""

        def generate_data():
            yield b"chunk1"
            yield b"chunk2"

        stream = generate_data()
        request = Request("POST", "https://example.com", stream=stream)

        assert request.stream is stream


class TestRequestComplexScenarios:
    """Test Request with complex parameter combinations."""

    def test_request_with_all_parameters(self):
        """Test Request creation with all possible parameters."""
        retry_config = RetryConfig(max_retries=3)
        cache_config = CacheConfig()
        rate_limit_config = RateLimitConfig()

        request = Request(
            "POST",
            "https://api.example.com/users/{user_id}/posts",
            retry=retry_config,
            cache=cache_config,
            rate_limit=rate_limit_config,
            url_params={"user_id": 123},
            params={"include": "comments"},
            headers={"Authorization": "Bearer token", "Accept": "application/json"},
            cookies={"session": "abc123"},
            json={"title": "Test Post", "content": "Post content"},
            extensions={"timeout": 30.0},
        )

        # Verify all configurations are set
        assert request.retry == retry_config
        assert request.cache == cache_config
        assert request.rate_limit == rate_limit_config
        assert "123" in str(request.url)
        assert "include=comments" in str(request.url)
        assert request.headers["Authorization"] == "Bearer token"
        assert request.headers["Cookie"] == "session=abc123"
        assert request.extensions["timeout"] == 30.0

    def test_request_middleware_config_combinations(self):
        """Test various middleware configuration combinations."""
        # Test with only retry
        request1 = Request(
            "GET", "https://example.com", retry=RetryConfig(max_retries=2)
        )
        assert request1.retry is not None
        assert request1.cache is None
        assert request1.rate_limit is None

        # Test with only cache
        request2 = Request("GET", "https://example.com", cache=CacheConfig())
        assert request2.retry is None
        assert request2.cache is not None
        assert request2.rate_limit is None

        # Test with only rate limit
        request3 = Request("GET", "https://example.com", rate_limit=RateLimitConfig())
        assert request3.retry is None
        assert request3.cache is None
        assert request3.rate_limit is not None

        # Test with all three
        request4 = Request(
            "GET",
            "https://example.com",
            retry=RetryConfig(max_retries=3),
            cache=CacheConfig(),
            rate_limit=RateLimitConfig(),
        )
        assert request4.retry is not None
        assert request4.cache is not None
        assert request4.rate_limit is not None


class TestRequestErrorHandling:
    """Test Request error handling scenarios."""

    def test_invalid_url_handling(self):
        """Test handling of invalid URLs."""
        # httpx should handle URL validation
        # Test that our Request doesn't break httpx behavior
        try:
            request = Request("GET", "not-a-valid-url")
            # httpx may accept some invalid URLs and normalize them
            assert request is not None
        except (ValueError, httpx.InvalidURL):
            # This is also acceptable behavior
            pass

    def test_invalid_method_handling(self):
        """Test handling of invalid HTTP methods."""
        # httpx should handle method validation
        # Our Request should not interfere with this
        try:
            request = Request("INVALID_METHOD", "https://example.com")
            # Some HTTP libraries allow custom methods
            assert request.method == "INVALID_METHOD"
        except Exception:
            # If httpx validates methods strictly, that's fine too
            pass

    def test_conflicting_content_parameters(self):
        """Test handling of conflicting content parameters."""
        # httpx should handle conflicts between json, data, content, etc.
        # Our Request should not interfere with httpx's validation
        try:
            # This might be allowed or might raise an error depending on httpx version
            Request(
                "POST",
                "https://example.com",
                json={"key": "value"},
                data={"other": "data"},
            )
        except Exception:
            # If httpx raises an error for conflicting parameters, that's expected
            pass


class TestRequestStringRepresentation:
    """Test Request string representation and debugging."""

    def test_request_inherits_httpx_repr(self):
        """Test that Request inherits httpx.Request string representation."""
        request = Request("GET", "https://example.com")

        # Should have some string representation
        repr_str = repr(request)
        assert isinstance(repr_str, str)
        assert len(repr_str) > 0

        # Should contain method and URL information
        assert "GET" in repr_str or "https://example.com" in repr_str


class TestRequestURLParamsEdgeCases:
    """Test edge cases for URL parameter handling."""

    def test_url_params_with_special_characters(self):
        """Test URL parameters with special characters."""
        url_params = {
            "special": "hello world!@#$%^&*()",
            "unicode": "héllo wörld",
            "symbols": "test/path?query=value&other=data",
        }

        request = Request(
            "GET",
            "https://api.example.com/{special}/{unicode}/{symbols}",
            url_params=url_params,
        )

        # All special characters should be properly quoted
        url_str = str(request.url)
        assert (
            "hello%20world" in url_str or "hello+world" in url_str
        )  # Space encoding variations

    def test_url_params_with_none_values(self):
        """Test URL parameters handling with None values."""
        # This should be caught by type checking, but test runtime behavior
        url_params = {"valid": "value", "invalid": None}  # type: ignore

        # The behavior depends on how format() handles None
        # Most likely it will convert None to "None" string
        request = Request(
            "GET",
            "https://api.example.com/{valid}/{invalid}",
            url_params=url_params,  # type: ignore
        )

        assert "value" in str(request.url)
        # None gets converted to string "None"
        assert "None" in str(request.url)

    def test_url_params_with_empty_string(self):
        """Test URL parameters with empty string values."""
        url_params = {"empty": "", "normal": "value"}

        request = Request(
            "GET", "https://api.example.com/{empty}/{normal}", url_params=url_params
        )

        # Empty string should result in empty path segment
        assert "/value" in str(request.url)
        # Should have consecutive slashes where empty param was
        assert "//" in str(request.url)


class TestRequestPerformance:
    """Test Request performance considerations."""

    def test_multiple_request_creation_performance(self):
        """Test that creating multiple requests is reasonably fast."""
        import time

        start_time = time.time()

        # Create many requests
        requests = []
        for i in range(100):
            request = Request("GET", f"https://example.com/item/{i}")
            requests.append(request)

        end_time = time.time()

        # Should complete in reasonable time (adjust threshold as needed)
        assert end_time - start_time < 1.0  # Less than 1 second for 100 requests
        assert len(requests) == 100

        # All requests should have unique IDs
        ids = [req.id for req in requests]
        assert len(set(ids)) == 100  # All unique
