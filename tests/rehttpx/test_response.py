"""Comprehensive tests for the Response class."""

import datetime
import json
from unittest.mock import Mock, patch
from dataclasses import dataclass
from typing import Optional

import httpx
import pytest

from rehttpx.response import Response
from rehttpx.request import Request


@dataclass
class UserModel:
    """Test model for deserialization tests."""

    id: int
    name: str
    email: str
    active: bool = True


@dataclass
class TestApiResponseModel:
    """Test API response model."""

    success: bool
    message: str
    data: dict
    count: Optional[int] = None


class TestResponseInitialization:
    """Test Response class initialization and wrapping."""

    def test_basic_initialization(self):
        """Test basic Response initialization with httpx.Response."""
        httpx_response = Mock(spec=httpx.Response)
        httpx_response.status_code = 200
        httpx_response.headers = httpx.Headers({"content-type": "application/json"})

        response = Response(httpx_response)

        assert response._response is httpx_response
        assert response.status_code == 200
        assert response.headers["content-type"] == "application/json"

    def test_initialization_wraps_httpx_response(self):
        """Test that Response properly wraps httpx.Response."""
        httpx_response = Mock(spec=httpx.Response)
        response = Response(httpx_response)

        # Should store the original response
        assert hasattr(response, "_response")
        assert response._response is httpx_response


class TestResponseProperties:
    """Test Response property delegation to httpx.Response."""

    def setup_method(self):
        """Set up mock httpx.Response for tests."""
        self.httpx_response = Mock(spec=httpx.Response)
        self.httpx_response.status_code = 200
        self.httpx_response.headers = httpx.Headers(
            {"content-type": "application/json"}
        )
        self.httpx_response.content = b'{"success": true}'
        self.httpx_response.text = '{"success": true}'
        self.httpx_response.url = httpx.URL("https://example.com")
        self.httpx_response.encoding = "utf-8"
        self.httpx_response.reason_phrase = "OK"
        self.httpx_response.http_version = "HTTP/1.1"
        self.httpx_response.elapsed = datetime.timedelta(seconds=1.5)
        self.httpx_response.extensions = {"custom": "data"}
        self.httpx_response.history = []
        self.httpx_response.is_closed = False
        self.httpx_response.is_stream_consumed = False
        self.httpx_response.default_encoding = "utf-8"
        self.httpx_response.charset_encoding = "utf-8"
        self.httpx_response.cookies = httpx.Cookies()
        self.httpx_response.links = {}
        self.httpx_response.num_bytes_downloaded = 1024

        # Status code properties
        self.httpx_response.is_informational = False
        self.httpx_response.is_success = True
        self.httpx_response.is_redirect = False
        self.httpx_response.is_client_error = False
        self.httpx_response.is_server_error = False
        self.httpx_response.is_error = False
        self.httpx_response.has_redirect_location = False

        self.response = Response(self.httpx_response)

    def test_status_code_property(self):
        """Test status_code property delegation."""
        assert self.response.status_code == 200

    def test_headers_property(self):
        """Test headers property delegation."""
        assert self.response.headers["content-type"] == "application/json"
        assert isinstance(self.response.headers, httpx.Headers)

    def test_content_property(self):
        """Test content property delegation."""
        assert self.response.content == b'{"success": true}'

    def test_text_property(self):
        """Test text property delegation."""
        assert self.response.text == '{"success": true}'

    def test_url_property(self):
        """Test url property delegation."""
        assert str(self.response.url) == "https://example.com"
        assert isinstance(self.response.url, httpx.URL)

    def test_encoding_property(self):
        """Test encoding property delegation."""
        assert self.response.encoding == "utf-8"

    def test_encoding_setter(self):
        """Test encoding property setter."""
        self.response.encoding = "latin-1"
        assert self.httpx_response.encoding == "latin-1"

    def test_reason_phrase_property(self):
        """Test reason_phrase property delegation."""
        assert self.response.reason_phrase == "OK"

    def test_http_version_property(self):
        """Test http_version property delegation."""
        assert self.response.http_version == "HTTP/1.1"

    def test_elapsed_property(self):
        """Test elapsed property delegation."""
        assert self.response.elapsed == datetime.timedelta(seconds=1.5)

    def test_elapsed_setter(self):
        """Test elapsed property setter."""
        new_elapsed = datetime.timedelta(seconds=2.0)
        self.response.elapsed = new_elapsed
        assert self.httpx_response.elapsed == new_elapsed

    def test_extensions_property(self):
        """Test extensions property delegation."""
        assert self.response.extensions["custom"] == "data"

    def test_history_property(self):
        """Test history property delegation with Response wrapping."""
        # Add some mock history responses
        history_response = Mock(spec=httpx.Response)
        history_response.status_code = 301
        self.httpx_response.history = [history_response]

        history = self.response.history
        assert len(history) == 1
        assert isinstance(history[0], Response)
        assert history[0].status_code == 301

    def test_is_closed_property(self):
        """Test is_closed property delegation."""
        assert self.response.is_closed is False

    def test_is_stream_consumed_property(self):
        """Test is_stream_consumed property delegation."""
        assert self.response.is_stream_consumed is False

    def test_default_encoding_property(self):
        """Test default_encoding property delegation."""
        assert self.response.default_encoding == "utf-8"

    def test_default_encoding_setter(self):
        """Test default_encoding property setter."""
        self.response.default_encoding = "latin-1"
        assert self.httpx_response.default_encoding == "latin-1"

    def test_charset_encoding_property(self):
        """Test charset_encoding property delegation."""
        assert self.response.charset_encoding == "utf-8"

    def test_cookies_property(self):
        """Test cookies property delegation."""
        assert isinstance(self.response.cookies, httpx.Cookies)

    def test_links_property(self):
        """Test links property delegation."""
        assert self.response.links == {}

    def test_num_bytes_downloaded_property(self):
        """Test num_bytes_downloaded property delegation."""
        assert self.response.num_bytes_downloaded == 1024


class TestResponseStatusProperties:
    """Test Response status code helper properties."""

    def test_is_informational_property(self):
        """Test is_informational property for 1xx status codes."""
        httpx_response = Mock(spec=httpx.Response)
        httpx_response.is_informational = True
        response = Response(httpx_response)

        assert response.is_informational is True

    def test_is_success_property(self):
        """Test is_success property for 2xx status codes."""
        httpx_response = Mock(spec=httpx.Response)
        httpx_response.is_success = True
        response = Response(httpx_response)

        assert response.is_success is True

    def test_is_redirect_property(self):
        """Test is_redirect property for 3xx status codes."""
        httpx_response = Mock(spec=httpx.Response)
        httpx_response.is_redirect = True
        response = Response(httpx_response)

        assert response.is_redirect is True

    def test_is_client_error_property(self):
        """Test is_client_error property for 4xx status codes."""
        httpx_response = Mock(spec=httpx.Response)
        httpx_response.is_client_error = True
        response = Response(httpx_response)

        assert response.is_client_error is True

    def test_is_server_error_property(self):
        """Test is_server_error property for 5xx status codes."""
        httpx_response = Mock(spec=httpx.Response)
        httpx_response.is_server_error = True
        response = Response(httpx_response)

        assert response.is_server_error is True

    def test_is_error_property(self):
        """Test is_error property for 4xx and 5xx status codes."""
        httpx_response = Mock(spec=httpx.Response)
        httpx_response.is_error = True
        response = Response(httpx_response)

        assert response.is_error is True

    def test_has_redirect_location_property(self):
        """Test has_redirect_location property."""
        httpx_response = Mock(spec=httpx.Response)
        httpx_response.has_redirect_location = True
        response = Response(httpx_response)

        assert response.has_redirect_location is True


class TestResponseRequestProperty:
    """Test Response request property handling."""

    def test_request_property_delegation(self):
        """Test that request property returns Request object."""
        mock_request = Mock(spec=Request)
        httpx_response = Mock(spec=httpx.Response)
        httpx_response.request = mock_request

        response = Response(httpx_response)

        assert response.request is mock_request

    def test_next_request_property_with_value(self):
        """Test next_request property when there is a next request."""
        mock_next_request = Mock(spec=Request)
        httpx_response = Mock(spec=httpx.Response)
        httpx_response.next_request = mock_next_request

        response = Response(httpx_response)

        assert response.next_request is mock_next_request

    def test_next_request_property_none(self):
        """Test next_request property when there is no next request."""
        httpx_response = Mock(spec=httpx.Response)
        httpx_response.next_request = None

        response = Response(httpx_response)

        assert response.next_request is None


class TestResponseJSONHandling:
    """Test Response JSON parsing functionality."""

    def test_json_method_delegation(self):
        """Test that json() method delegates to httpx.Response."""
        json_data = {"success": True, "data": {"id": 1, "name": "test"}}
        httpx_response = Mock(spec=httpx.Response)
        httpx_response.json.return_value = json_data

        response = Response(httpx_response)
        result = response.json()

        assert result == json_data
        httpx_response.json.assert_called_once_with()

    def test_json_method_with_kwargs(self):
        """Test that json() method passes kwargs to httpx.Response.json()."""
        json_data = {"value": 3.14159}
        httpx_response = Mock(spec=httpx.Response)
        httpx_response.json.return_value = json_data

        response = Response(httpx_response)
        result = response.json(parse_float=str)

        httpx_response.json.assert_called_once_with(parse_float=str)
        assert result == json_data

    def test_json_decode_error_propagation(self):
        """Test that JSON decode errors are properly propagated."""
        httpx_response = Mock(spec=httpx.Response)
        httpx_response.json.side_effect = json.JSONDecodeError("Invalid JSON", "", 0)

        response = Response(httpx_response)

        with pytest.raises(json.JSONDecodeError):
            response.json()


class TestResponseModelDeserialization:
    """Test Response model deserialization functionality."""

    @patch("rehttpx.response.deserialize")
    def test_to_model_method(self, mock_deserialize):
        """Test to_model method with successful deserialization."""
        json_data = {"id": 1, "name": "Alice", "email": "alice@example.com"}
        user_instance = UserModel(id=1, name="Alice", email="alice@example.com")

        httpx_response = Mock(spec=httpx.Response)
        httpx_response.json.return_value = json_data

        mock_deserialize.return_value = user_instance

        response = Response(httpx_response)
        result = response.to_model(UserModel)

        assert result is user_instance
        mock_deserialize.assert_called_once_with(json_data, UserModel)

    @patch("rehttpx.response.deserialize")
    def test_to_model_with_complex_model(self, mock_deserialize):
        """Test to_model method with complex nested model."""
        json_data = {
            "success": True,
            "message": "Operation completed",
            "data": {"key": "value"},
            "count": 42,
        }
        api_response = TestApiResponseModel(
            success=True, message="Operation completed", data={"key": "value"}, count=42
        )

        httpx_response = Mock(spec=httpx.Response)
        httpx_response.json.return_value = json_data

        mock_deserialize.return_value = api_response

        response = Response(httpx_response)
        result = response.to_model(TestApiResponseModel)

        assert result is api_response
        mock_deserialize.assert_called_once_with(json_data, TestApiResponseModel)

    @patch("rehttpx.response.deserialize")
    def test_to_model_deserialization_error(self, mock_deserialize):
        """Test to_model method when deserialization fails."""
        from rehttpx.serialization.serialization import DeserializationError

        json_data = {"invalid": "data"}
        httpx_response = Mock(spec=httpx.Response)
        httpx_response.json.return_value = json_data

        mock_deserialize.side_effect = DeserializationError("Cannot deserialize")

        response = Response(httpx_response)

        with pytest.raises(DeserializationError):
            response.to_model(UserModel)

    def test_to_model_json_decode_error(self):
        """Test to_model method when JSON parsing fails."""
        httpx_response = Mock(spec=httpx.Response)
        httpx_response.json.side_effect = json.JSONDecodeError("Invalid JSON", "", 0)

        response = Response(httpx_response)

        with pytest.raises(json.JSONDecodeError):
            response.to_model(UserModel)


class TestResponseErrorHandling:
    """Test Response error handling functionality."""

    @patch("rehttpx.response.handle_response")
    def test_raise_for_status_success(self, mock_handle_response):
        """Test raise_for_status with successful response."""
        httpx_response = Mock(spec=httpx.Response)
        httpx_response.status_code = 200

        response = Response(httpx_response)
        result = response.raise_for_status()

        # Should return self for method chaining
        assert result is response
        mock_handle_response.assert_called_once_with(response)

    @patch("rehttpx.response.handle_response")
    def test_raise_for_status_error(self, mock_handle_response):
        """Test raise_for_status with error response."""
        httpx_response = Mock(spec=httpx.Response)
        httpx_response.status_code = 404

        mock_handle_response.side_effect = httpx.HTTPStatusError(
            "404 Not Found", request=Mock(), response=httpx_response
        )

        response = Response(httpx_response)

        with pytest.raises(httpx.HTTPStatusError):
            response.raise_for_status()

        mock_handle_response.assert_called_once_with(response)

    @patch("rehttpx.response.handle_response")
    def test_raise_for_status_method_chaining(self, mock_handle_response):
        """Test that raise_for_status supports method chaining."""
        httpx_response = Mock(spec=httpx.Response)
        httpx_response.status_code = 200
        httpx_response.json.return_value = {"data": "value"}

        response = Response(httpx_response)

        # Should be able to chain methods
        result = response.raise_for_status().json()

        assert result == {"data": "value"}
        mock_handle_response.assert_called_once_with(response)


class TestResponseStreamingMethods:
    """Test Response streaming method delegation."""

    def setup_method(self):
        """Set up mock httpx.Response for streaming tests."""
        self.httpx_response = Mock(spec=httpx.Response)
        self.response = Response(self.httpx_response)

    def test_read_method(self):
        """Test read method delegation."""
        content = b"response content"
        self.httpx_response.read.return_value = content

        result = self.response.read()

        assert result == content
        self.httpx_response.read.assert_called_once()

    def test_iter_bytes_method(self):
        """Test iter_bytes method delegation."""
        chunks = [b"chunk1", b"chunk2", b"chunk3"]
        self.httpx_response.iter_bytes.return_value = iter(chunks)

        result = list(self.response.iter_bytes())

        assert result == chunks
        self.httpx_response.iter_bytes.assert_called_once_with(None)

    def test_iter_bytes_with_chunk_size(self):
        """Test iter_bytes method with chunk size."""
        chunks = [b"chunk1", b"chunk2"]
        self.httpx_response.iter_bytes.return_value = iter(chunks)

        result = list(self.response.iter_bytes(chunk_size=1024))

        assert result == chunks
        self.httpx_response.iter_bytes.assert_called_once_with(1024)

    def test_iter_text_method(self):
        """Test iter_text method delegation."""
        chunks = ["text1", "text2", "text3"]
        self.httpx_response.iter_text.return_value = iter(chunks)

        result = list(self.response.iter_text())

        assert result == chunks
        self.httpx_response.iter_text.assert_called_once_with(None)

    def test_iter_text_with_chunk_size(self):
        """Test iter_text method with chunk size."""
        chunks = ["text1", "text2"]
        self.httpx_response.iter_text.return_value = iter(chunks)

        result = list(self.response.iter_text(chunk_size=512))

        assert result == chunks
        self.httpx_response.iter_text.assert_called_once_with(512)

    def test_iter_lines_method(self):
        """Test iter_lines method delegation."""
        lines = ["line1", "line2", "line3"]
        self.httpx_response.iter_lines.return_value = iter(lines)

        result = list(self.response.iter_lines())

        assert result == lines
        self.httpx_response.iter_lines.assert_called_once()

    def test_iter_raw_method(self):
        """Test iter_raw method delegation."""
        chunks = [b"raw1", b"raw2", b"raw3"]
        self.httpx_response.iter_raw.return_value = iter(chunks)

        result = list(self.response.iter_raw())

        assert result == chunks
        self.httpx_response.iter_raw.assert_called_once_with(None)

    def test_iter_raw_with_chunk_size(self):
        """Test iter_raw method with chunk size."""
        chunks = [b"raw1", b"raw2"]
        self.httpx_response.iter_raw.return_value = iter(chunks)

        result = list(self.response.iter_raw(chunk_size=2048))

        assert result == chunks
        self.httpx_response.iter_raw.assert_called_once_with(2048)

    def test_close_method(self):
        """Test close method delegation."""
        self.response.close()
        self.httpx_response.close.assert_called_once()


class TestResponseAsyncStreamingMethods:
    """Test Response async streaming method delegation."""

    def setup_method(self):
        """Set up mock httpx.Response for async streaming tests."""
        self.httpx_response = Mock(spec=httpx.Response)
        self.response = Response(self.httpx_response)

    async def test_aread_method(self):
        """Test aread method delegation."""
        content = b"async response content"
        self.httpx_response.aread.return_value = content

        result = await self.response.aread()

        assert result == content
        self.httpx_response.aread.assert_called_once()

    async def test_aiter_bytes_method(self):
        """Test aiter_bytes method delegation."""
        chunks = [b"achunk1", b"achunk2", b"achunk3"]

        async def async_chunks():
            for chunk in chunks:
                yield chunk

        self.httpx_response.aiter_bytes.return_value = async_chunks()

        result = []
        async for chunk in self.response.aiter_bytes():
            result.append(chunk)

        assert result == chunks
        self.httpx_response.aiter_bytes.assert_called_once_with(None)

    async def test_aiter_bytes_with_chunk_size(self):
        """Test aiter_bytes method with chunk size."""
        chunks = [b"achunk1", b"achunk2"]

        async def async_chunks():
            for chunk in chunks:
                yield chunk

        self.httpx_response.aiter_bytes.return_value = async_chunks()

        result = []
        async for chunk in self.response.aiter_bytes(chunk_size=1024):
            result.append(chunk)

        assert result == chunks
        self.httpx_response.aiter_bytes.assert_called_once_with(1024)

    async def test_aiter_text_method(self):
        """Test aiter_text method delegation."""
        chunks = ["atext1", "atext2", "atext3"]

        async def async_chunks():
            for chunk in chunks:
                yield chunk

        self.httpx_response.aiter_text.return_value = async_chunks()

        result = []
        async for chunk in self.response.aiter_text():
            result.append(chunk)

        assert result == chunks
        self.httpx_response.aiter_text.assert_called_once_with(None)

    async def test_aiter_text_with_chunk_size(self):
        """Test aiter_text method with chunk size."""
        chunks = ["atext1", "atext2"]

        async def async_chunks():
            for chunk in chunks:
                yield chunk

        self.httpx_response.aiter_text.return_value = async_chunks()

        result = []
        async for chunk in self.response.aiter_text(chunk_size=512):
            result.append(chunk)

        assert result == chunks
        self.httpx_response.aiter_text.assert_called_once_with(512)

    async def test_aiter_lines_method(self):
        """Test aiter_lines method delegation."""
        lines = ["aline1", "aline2", "aline3"]

        async def async_lines():
            for line in lines:
                yield line

        self.httpx_response.aiter_lines.return_value = async_lines()

        result = []
        async for line in self.response.aiter_lines():
            result.append(line)

        assert result == lines
        self.httpx_response.aiter_lines.assert_called_once()

    async def test_aiter_raw_method(self):
        """Test aiter_raw method delegation."""
        chunks = [b"araw1", b"araw2", b"araw3"]

        async def async_chunks():
            for chunk in chunks:
                yield chunk

        self.httpx_response.aiter_raw.return_value = async_chunks()

        result = []
        async for chunk in self.response.aiter_raw():
            result.append(chunk)

        assert result == chunks
        self.httpx_response.aiter_raw.assert_called_once_with(None)

    async def test_aiter_raw_with_chunk_size(self):
        """Test aiter_raw method with chunk size."""
        chunks = [b"araw1", b"araw2"]

        async def async_chunks():
            for chunk in chunks:
                yield chunk

        self.httpx_response.aiter_raw.return_value = async_chunks()

        result = []
        async for chunk in self.response.aiter_raw(chunk_size=2048):
            result.append(chunk)

        assert result == chunks
        self.httpx_response.aiter_raw.assert_called_once_with(2048)

    async def test_aclose_method(self):
        """Test aclose method delegation."""
        await self.response.aclose()
        self.httpx_response.aclose.assert_called_once()


class TestResponseStringRepresentation:
    """Test Response string representation."""

    def test_repr_method(self):
        """Test Response __repr__ method."""
        httpx_response = Mock(spec=httpx.Response)
        httpx_response.status_code = 200
        httpx_response.reason_phrase = "OK"

        response = Response(httpx_response)
        repr_str = repr(response)

        assert repr_str == "<Response [200 OK]>"

    def test_repr_with_different_status(self):
        """Test Response __repr__ method with different status codes."""
        test_cases = [
            (201, "Created"),
            (404, "Not Found"),
            (500, "Internal Server Error"),
            (301, "Moved Permanently"),
        ]

        for status_code, reason_phrase in test_cases:
            httpx_response = Mock(spec=httpx.Response)
            httpx_response.status_code = status_code
            httpx_response.reason_phrase = reason_phrase

            response = Response(httpx_response)
            repr_str = repr(response)

            expected = f"<Response [{status_code} {reason_phrase}]>"
            assert repr_str == expected


class TestResponseHTTPXCompatibility:
    """Test Response compatibility with httpx.Response interface."""

    def test_response_wraps_all_httpx_properties(self):
        """Test that Response provides access to all httpx.Response properties."""
        httpx_response = Mock(spec=httpx.Response)

        # Set up all the properties with mock values
        properties = [
            "status_code",
            "headers",
            "content",
            "text",
            "url",
            "encoding",
            "reason_phrase",
            "http_version",
            "elapsed",
            "extensions",
            "history",
            "is_closed",
            "is_stream_consumed",
            "default_encoding",
            "charset_encoding",
            "is_informational",
            "is_success",
            "is_redirect",
            "is_client_error",
            "is_server_error",
            "is_error",
            "has_redirect_location",
            "cookies",
            "links",
            "num_bytes_downloaded",
            "request",
            "next_request",
        ]

        # Set mock values for all properties
        for prop in properties:
            if prop == "history":
                setattr(httpx_response, prop, [Mock()])
            else:
                setattr(httpx_response, prop, Mock())

        response = Response(httpx_response)

        # Verify all properties are accessible
        for prop in properties:
            assert hasattr(response, prop), f"Response missing property: {prop}"

    def test_response_wraps_all_httpx_methods(self):
        """Test that Response provides access to all httpx.Response methods."""
        httpx_response = Mock(spec=httpx.Response)

        # Set up methods
        methods = [
            "json",
            "read",
            "iter_bytes",
            "iter_text",
            "iter_lines",
            "iter_raw",
            "close",
            "aread",
            "aiter_bytes",
            "aiter_text",
            "aiter_lines",
            "aiter_raw",
            "aclose",
        ]

        response = Response(httpx_response)

        # Verify all methods are accessible
        for method in methods:
            assert hasattr(response, method), f"Response missing method: {method}"
            assert callable(getattr(response, method)), (
                f"Response.{method} is not callable"
            )

    def test_response_can_replace_httpx_response(self):
        """Test that Response can be used as a drop-in replacement for httpx.Response."""
        httpx_response = Mock(spec=httpx.Response)
        httpx_response.status_code = 200
        httpx_response.json.return_value = {"data": "value"}
        httpx_response.text = "response text"

        response = Response(httpx_response)

        # Should be able to use Response like httpx.Response
        assert response.status_code == 200
        assert response.json() == {"data": "value"}
        assert response.text == "response text"


class TestResponseIntegration:
    """Integration tests for Response functionality."""

    def test_response_with_real_request_object(self):
        """Test Response with real Request object."""
        from rehttpx.request import Request

        # Create a real Request object
        request = Request("GET", "https://api.example.com/users")

        # Mock httpx.Response with the request
        httpx_response = Mock(spec=httpx.Response)
        httpx_response.request = request
        httpx_response.status_code = 200
        httpx_response.json.return_value = {"users": []}

        response = Response(httpx_response)

        # Should be able to access request
        assert response.request is request
        assert response.request.method == "GET"
        assert str(response.request.url) == "https://api.example.com/users"

    def test_response_full_workflow(self):
        """Test complete Response workflow with deserialization."""
        json_data = {
            "id": 1,
            "name": "Alice Smith",
            "email": "alice@example.com",
            "active": True,
        }

        httpx_response = Mock(spec=httpx.Response)
        httpx_response.status_code = 200
        httpx_response.is_success = True
        httpx_response.json.return_value = json_data

        response = Response(httpx_response)

        # Test status checking
        assert response.is_success is True
        assert response.status_code == 200

        # Test JSON parsing
        assert response.json() == json_data

        # Test model deserialization
        with patch("rehttpx.response.deserialize") as mock_deserialize:
            user = UserModel(
                id=1, name="Alice Smith", email="alice@example.com", active=True
            )
            mock_deserialize.return_value = user

            result = response.to_model(UserModel)

            assert result is user
            mock_deserialize.assert_called_once_with(json_data, UserModel)

    def test_response_error_workflow(self):
        """Test Response error handling workflow."""
        httpx_response = Mock(spec=httpx.Response)
        httpx_response.status_code = 404
        httpx_response.is_error = True
        httpx_response.is_client_error = True

        response = Response(httpx_response)

        # Test status checking
        assert response.is_error is True
        assert response.is_client_error is True
        assert response.status_code == 404

        # Test error handling
        with patch("rehttpx.response.handle_response") as mock_handle:
            mock_handle.side_effect = httpx.HTTPStatusError(
                "404 Not Found", request=Mock(), response=httpx_response
            )

            with pytest.raises(httpx.HTTPStatusError):
                response.raise_for_status()


class TestResponseEdgeCases:
    """Test Response edge cases and error conditions."""

    def test_response_with_none_request(self):
        """Test Response when httpx.Response.request is None."""
        httpx_response = Mock(spec=httpx.Response)
        httpx_response.request = None

        response = Response(httpx_response)

        # Should handle None request gracefully
        assert response.request is None

    def test_response_with_empty_history(self):
        """Test Response with empty history."""
        httpx_response = Mock(spec=httpx.Response)
        httpx_response.history = []

        response = Response(httpx_response)

        assert response.history == []

    def test_response_with_no_content(self):
        """Test Response with no content."""
        httpx_response = Mock(spec=httpx.Response)
        httpx_response.content = b""
        httpx_response.text = ""

        response = Response(httpx_response)

        assert response.content == b""
        assert response.text == ""

    def test_response_encoding_edge_cases(self):
        """Test Response encoding handling edge cases."""
        httpx_response = Mock(spec=httpx.Response)
        httpx_response.encoding = None
        httpx_response.charset_encoding = None

        response = Response(httpx_response)

        assert response.encoding is None
        assert response.charset_encoding is None
