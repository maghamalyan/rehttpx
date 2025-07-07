"""Comprehensive tests for the API utility functions."""

from unittest.mock import Mock, patch, AsyncMock

import httpx
import pytest
from httpx._config import DEFAULT_TIMEOUT_CONFIG

from rehttpx.client.api import (
    request,
    get,
    post,
    put,
    patch as _patch,
    delete,
    head,
    options,
)
from rehttpx.client.client import ReClient
from rehttpx.response import Response


class TestAPIRequest:
    """Test the generic request function."""

    async def test_request_basic(self):
        """Test basic request function call."""
        mock_response = Mock(spec=Response)
        mock_response.status_code = 200

        with patch.object(
            ReClient, "request", return_value=mock_response
        ) as mock_request:
            response = await request("GET", "https://example.com")

            assert response is mock_response
            mock_request.assert_called_once()

            # Check call arguments
            call_args = mock_request.call_args
            assert call_args[1]["method"] == "GET"
            assert call_args[1]["url"] == "https://example.com"

    async def test_request_with_all_parameters(self):
        """Test request function with all parameters."""
        mock_response = Mock(spec=Response)
        mock_response.status_code = 200

        with patch.object(
            ReClient, "request", return_value=mock_response
        ) as mock_request:
            response = await request(
                "POST",
                "https://example.com",
                url_params={"user_id": "123"},
                params={"limit": 10},
                content=b"raw content",
                data={"key": "value"},
                files={"file": b"file content"},
                json={"json": "data"},
                model={"model": "data"},
                headers={"Authorization": "Bearer token"},
                cookies={"session": "abc123"},
                auth=httpx.BasicAuth("user", "pass"),
                proxy="http://proxy.example.com",
                timeout=30.0,
                follow_redirects=True,
                verify=False,
                trust_env=False,
            )

            assert response is mock_response
            mock_request.assert_called_once()

            # Check that parameters were passed correctly to client.request()
            call_args = mock_request.call_args
            assert call_args[1]["method"] == "POST"
            assert call_args[1]["url"] == "https://example.com"
            assert call_args[1]["url_params"] == {"user_id": "123"}
            assert call_args[1]["params"] == {"limit": 10}
            assert call_args[1]["content"] == b"raw content"
            assert call_args[1]["data"] == {"key": "value"}
            assert call_args[1]["files"] == {"file": b"file content"}
            assert call_args[1]["json"] == {"json": "data"}
            assert call_args[1]["model"] == {"model": "data"}
            assert call_args[1]["headers"] == {"Authorization": "Bearer token"}
            assert isinstance(call_args[1]["auth"], httpx.BasicAuth)
            assert call_args[1]["follow_redirects"] is True
            # Note: cookies, proxy, verify, timeout, trust_env are passed to ReClient constructor, not request()

    async def test_request_creates_client_with_correct_params(self):
        """Test that request function creates ReClient with correct parameters."""
        mock_response = Mock(spec=Response)

        with patch.object(ReClient, "__init__", return_value=None) as mock_init:
            with patch.object(ReClient, "__aenter__", return_value=Mock(spec=ReClient)):
                with patch.object(ReClient, "__aexit__", return_value=None):
                    mock_client = Mock(spec=ReClient)
                    mock_client.request = AsyncMock(return_value=mock_response)

                    with patch.object(ReClient, "__aenter__", return_value=mock_client):
                        await request(
                            "GET",
                            "https://example.com",
                            cookies={"session": "abc123"},
                            proxy="http://proxy.example.com",
                            verify=False,
                            timeout=30.0,
                            trust_env=False,
                        )

            # Check that ReClient was initialized with correct parameters
            mock_init.assert_called_once()
            init_kwargs = mock_init.call_args[1]
            assert init_kwargs["cookies"] == {"session": "abc123"}
            assert init_kwargs["proxy"] == "http://proxy.example.com"
            assert init_kwargs["verify"] is False
            assert init_kwargs["timeout"] == 30.0
            assert init_kwargs["trust_env"] is False

    async def test_request_auth_parameter_handling(self):
        """Test that auth parameter is handled correctly."""
        mock_response = Mock(spec=Response)
        mock_client = Mock(spec=ReClient)
        mock_client.request = AsyncMock(return_value=mock_response)

        with patch.object(ReClient, "__aenter__", return_value=mock_client):
            with patch.object(ReClient, "__aexit__", return_value=None):
                # Test with auth provided
                auth = httpx.BasicAuth("user", "pass")
                await request("GET", "https://example.com", auth=auth)

                call_args = mock_client.request.call_args
                assert call_args[1]["auth"] is auth

                # Test with auth as None (should use USE_CLIENT_DEFAULT)
                await request("GET", "https://example.com", auth=None)

                call_args = mock_client.request.call_args
                assert call_args[1]["auth"] == httpx.USE_CLIENT_DEFAULT


class TestAPIGetMethod:
    """Test the GET method function."""

    async def test_get_basic(self):
        """Test basic GET request."""
        mock_response = Mock(spec=Response)
        mock_response.status_code = 200

        with patch(
            "rehttpx.client.api.request", return_value=mock_response
        ) as mock_request:
            response = await get("https://example.com")

            assert response is mock_response
            mock_request.assert_called_once_with(
                "GET",
                "https://example.com",
                url_params=None,
                params=None,
                headers=None,
                cookies=None,
                auth=None,
                proxy=None,
                follow_redirects=False,
                verify=True,
                timeout=DEFAULT_TIMEOUT_CONFIG,
                trust_env=True,
            )

    async def test_get_with_parameters(self):
        """Test GET request with parameters."""
        mock_response = Mock(spec=Response)

        with patch(
            "rehttpx.client.api.request", return_value=mock_response
        ) as mock_request:
            response = await get(
                "https://example.com",
                url_params={"user_id": "123"},
                params={"limit": 10},
                headers={"Authorization": "Bearer token"},
                cookies={"session": "abc123"},
                auth=httpx.BasicAuth("user", "pass"),
                proxy="http://proxy.example.com",
                follow_redirects=True,
                verify=False,
                timeout=30.0,
                trust_env=False,
            )

            assert response is mock_response
            mock_request.assert_called_once()

            # Check the call arguments
            call_args = mock_request.call_args
            assert call_args[0][0] == "GET"
            assert call_args[0][1] == "https://example.com"
            assert call_args[1]["url_params"] == {"user_id": "123"}
            assert call_args[1]["params"] == {"limit": 10}
            assert call_args[1]["headers"] == {"Authorization": "Bearer token"}
            assert call_args[1]["cookies"] == {"session": "abc123"}
            assert isinstance(call_args[1]["auth"], httpx.BasicAuth)
            assert call_args[1]["proxy"] == "http://proxy.example.com"
            assert call_args[1]["follow_redirects"] is True
            assert call_args[1]["verify"] is False
            assert call_args[1]["timeout"] == 30.0
            assert call_args[1]["trust_env"] is False

    async def test_get_no_body_parameters(self):
        """Test that GET function doesn't accept body parameters."""
        # This test verifies the function signature doesn't include
        # data, files, json, model, or content parameters
        import inspect

        sig = inspect.signature(get)
        param_names = list(sig.parameters.keys())

        # These parameters should NOT be in GET function
        body_params = ["data", "files", "json", "model", "content"]
        for param in body_params:
            assert param not in param_names, (
                f"GET function should not have {param} parameter"
            )


class TestAPIPostMethod:
    """Test the POST method function."""

    async def test_post_basic(self):
        """Test basic POST request."""
        mock_response = Mock(spec=Response)
        mock_response.status_code = 201

        with patch(
            "rehttpx.client.api.request", return_value=mock_response
        ) as mock_request:
            response = await post("https://example.com")

            assert response is mock_response
            mock_request.assert_called_once_with(
                "POST",
                "https://example.com",
                url_params=None,
                content=None,
                data=None,
                files=None,
                json=None,
                model=None,
                params=None,
                headers=None,
                cookies=None,
                auth=None,
                proxy=None,
                follow_redirects=False,
                verify=True,
                timeout=DEFAULT_TIMEOUT_CONFIG,
                trust_env=True,
            )

    async def test_post_with_json(self):
        """Test POST request with JSON data."""
        mock_response = Mock(spec=Response)
        json_data = {"key": "value"}

        with patch(
            "rehttpx.client.api.request", return_value=mock_response
        ) as mock_request:
            response = await post("https://example.com", json=json_data)

            assert response is mock_response
            call_args = mock_request.call_args
            assert call_args[0][0] == "POST"
            assert call_args[1]["json"] == json_data

    async def test_post_with_data(self):
        """Test POST request with form data."""
        mock_response = Mock(spec=Response)
        form_data = {"key": "value"}

        with patch(
            "rehttpx.client.api.request", return_value=mock_response
        ) as mock_request:
            response = await post("https://example.com", data=form_data)

            assert response is mock_response
            call_args = mock_request.call_args
            assert call_args[0][0] == "POST"
            assert call_args[1]["data"] == form_data

    async def test_post_with_files(self):
        """Test POST request with file upload."""
        mock_response = Mock(spec=Response)
        files = {"file": b"file content"}

        with patch(
            "rehttpx.client.api.request", return_value=mock_response
        ) as mock_request:
            response = await post("https://example.com", files=files)

            assert response is mock_response
            call_args = mock_request.call_args
            assert call_args[0][0] == "POST"
            assert call_args[1]["files"] == files

    async def test_post_with_model(self):
        """Test POST request with model serialization."""
        mock_response = Mock(spec=Response)
        model_data = {"model": "data"}

        with patch(
            "rehttpx.client.api.request", return_value=mock_response
        ) as mock_request:
            response = await post("https://example.com", model=model_data)

            assert response is mock_response
            call_args = mock_request.call_args
            assert call_args[0][0] == "POST"
            assert call_args[1]["model"] == model_data

    async def test_post_with_content(self):
        """Test POST request with raw content."""
        mock_response = Mock(spec=Response)
        content = b"raw content"

        with patch(
            "rehttpx.client.api.request", return_value=mock_response
        ) as mock_request:
            response = await post("https://example.com", content=content)

            assert response is mock_response
            call_args = mock_request.call_args
            assert call_args[0][0] == "POST"
            assert call_args[1]["content"] == content


class TestAPIPutMethod:
    """Test the PUT method function."""

    async def test_put_basic(self):
        """Test basic PUT request."""
        mock_response = Mock(spec=Response)

        with patch(
            "rehttpx.client.api.request", return_value=mock_response
        ) as mock_request:
            response = await put("https://example.com")

            assert response is mock_response
            call_args = mock_request.call_args
            assert call_args[0][0] == "PUT"
            assert call_args[0][1] == "https://example.com"

    async def test_put_with_all_body_parameters(self):
        """Test PUT request with all body parameters."""
        mock_response = Mock(spec=Response)

        with patch(
            "rehttpx.client.api.request", return_value=mock_response
        ) as mock_request:
            response = await put(
                "https://example.com",
                url_params={"id": "123"},
                content=b"raw content",
                data={"key": "value"},
                files={"file": b"file content"},
                json={"json": "data"},
                model={"model": "data"},
                params={"limit": 10},
                headers={"Content-Type": "application/json"},
                cookies={"session": "abc123"},
                auth=httpx.BasicAuth("user", "pass"),
                proxy="http://proxy.example.com",
                follow_redirects=True,
                verify=False,
                timeout=30.0,
                trust_env=False,
            )

            assert response is mock_response
            call_args = mock_request.call_args
            assert call_args[0][0] == "PUT"
            assert call_args[1]["url_params"] == {"id": "123"}
            assert call_args[1]["content"] == b"raw content"
            assert call_args[1]["data"] == {"key": "value"}
            assert call_args[1]["files"] == {"file": b"file content"}
            assert call_args[1]["json"] == {"json": "data"}
            assert call_args[1]["model"] == {"model": "data"}


class TestAPIPatchMethod:
    """Test the PATCH method function."""

    async def test_patch_basic(self):
        """Test basic PATCH request."""
        mock_response = Mock(spec=Response)

        with patch(
            "rehttpx.client.api.request", return_value=mock_response
        ) as mock_request:
            response = await _patch("https://example.com")

            assert response is mock_response
            call_args = mock_request.call_args
            assert call_args[0][0] == "PATCH"
            assert call_args[0][1] == "https://example.com"

    async def test_patch_with_json(self):
        """Test PATCH request with JSON data."""
        mock_response = Mock(spec=Response)
        json_data = {"key": "updated_value"}

        with patch(
            "rehttpx.client.api.request", return_value=mock_response
        ) as mock_request:
            response = await _patch("https://example.com", json=json_data)

            assert response is mock_response
            call_args = mock_request.call_args
            assert call_args[0][0] == "PATCH"
            assert call_args[1]["json"] == json_data


class TestAPIDeleteMethod:
    """Test the DELETE method function."""

    async def test_delete_basic(self):
        """Test basic DELETE request."""
        mock_response = Mock(spec=Response)

        with patch(
            "rehttpx.client.api.request", return_value=mock_response
        ) as mock_request:
            response = await delete("https://example.com")

            assert response is mock_response
            mock_request.assert_called_once_with(
                "DELETE",
                "https://example.com",
                url_params=None,
                params=None,
                headers=None,
                cookies=None,
                auth=None,
                proxy=None,
                follow_redirects=False,
                timeout=DEFAULT_TIMEOUT_CONFIG,
                verify=True,
                trust_env=True,
            )

    async def test_delete_with_parameters(self):
        """Test DELETE request with parameters."""
        mock_response = Mock(spec=Response)

        with patch(
            "rehttpx.client.api.request", return_value=mock_response
        ) as mock_request:
            response = await delete(
                "https://example.com",
                url_params={"id": "123"},
                params={"force": True},
                headers={"Authorization": "Bearer token"},
                cookies={"session": "abc123"},
                auth=httpx.BasicAuth("user", "pass"),
                proxy="http://proxy.example.com",
                follow_redirects=True,
                timeout=30.0,
                verify=False,
                trust_env=False,
            )

            assert response is mock_response
            call_args = mock_request.call_args
            assert call_args[0][0] == "DELETE"
            assert call_args[1]["url_params"] == {"id": "123"}
            assert call_args[1]["params"] == {"force": True}

    async def test_delete_no_body_parameters(self):
        """Test that DELETE function doesn't accept body parameters."""
        import inspect

        sig = inspect.signature(delete)
        param_names = list(sig.parameters.keys())

        # These parameters should NOT be in DELETE function
        body_params = ["data", "files", "json", "model", "content"]
        for param in body_params:
            assert param not in param_names, (
                f"DELETE function should not have {param} parameter"
            )


class TestAPIHeadMethod:
    """Test the HEAD method function."""

    async def test_head_basic(self):
        """Test basic HEAD request."""
        mock_response = Mock(spec=Response)

        with patch(
            "rehttpx.client.api.request", return_value=mock_response
        ) as mock_request:
            response = await head("https://example.com")

            assert response is mock_response
            mock_request.assert_called_once_with(
                "HEAD",
                "https://example.com",
                url_params=None,
                params=None,
                headers=None,
                cookies=None,
                auth=None,
                proxy=None,
                follow_redirects=False,
                verify=True,
                timeout=DEFAULT_TIMEOUT_CONFIG,
                trust_env=True,
            )

    async def test_head_with_parameters(self):
        """Test HEAD request with parameters."""
        mock_response = Mock(spec=Response)

        with patch(
            "rehttpx.client.api.request", return_value=mock_response
        ) as mock_request:
            response = await head(
                "https://example.com",
                url_params={"id": "123"},
                params={"check": True},
                headers={"Authorization": "Bearer token"},
            )

            assert response is mock_response
            call_args = mock_request.call_args
            assert call_args[0][0] == "HEAD"
            assert call_args[1]["url_params"] == {"id": "123"}
            assert call_args[1]["params"] == {"check": True}

    async def test_head_no_body_parameters(self):
        """Test that HEAD function doesn't accept body parameters."""
        import inspect

        sig = inspect.signature(head)
        param_names = list(sig.parameters.keys())

        # These parameters should NOT be in HEAD function
        body_params = ["data", "files", "json", "model", "content"]
        for param in body_params:
            assert param not in param_names, (
                f"HEAD function should not have {param} parameter"
            )


class TestAPIOptionsMethod:
    """Test the OPTIONS method function."""

    async def test_options_basic(self):
        """Test basic OPTIONS request."""
        mock_response = Mock(spec=Response)

        with patch(
            "rehttpx.client.api.request", return_value=mock_response
        ) as mock_request:
            response = await options("https://example.com")

            assert response is mock_response
            mock_request.assert_called_once_with(
                "OPTIONS",
                "https://example.com",
                url_params=None,
                params=None,
                headers=None,
                cookies=None,
                auth=None,
                proxy=None,
                follow_redirects=False,
                verify=True,
                timeout=DEFAULT_TIMEOUT_CONFIG,
                trust_env=True,
            )

    async def test_options_with_parameters(self):
        """Test OPTIONS request with parameters."""
        mock_response = Mock(spec=Response)

        with patch(
            "rehttpx.client.api.request", return_value=mock_response
        ) as mock_request:
            response = await options(
                "https://example.com",
                url_params={"endpoint": "api"},
                params={"version": "1"},
                headers={"Authorization": "Bearer token"},
            )

            assert response is mock_response
            call_args = mock_request.call_args
            assert call_args[0][0] == "OPTIONS"
            assert call_args[1]["url_params"] == {"endpoint": "api"}
            assert call_args[1]["params"] == {"version": "1"}

    async def test_options_no_body_parameters(self):
        """Test that OPTIONS function doesn't accept body parameters."""
        import inspect

        sig = inspect.signature(options)
        param_names = list(sig.parameters.keys())

        # These parameters should NOT be in OPTIONS function
        body_params = ["data", "files", "json", "model", "content"]
        for param in body_params:
            assert param not in param_names, (
                f"OPTIONS function should not have {param} parameter"
            )


class TestAPIErrorHandling:
    """Test error handling in API functions."""

    async def test_request_error_propagation(self):
        """Test that request errors are properly propagated."""
        with patch(
            "rehttpx.client.api.request",
            side_effect=httpx.RequestError("Connection failed"),
        ):
            with pytest.raises(httpx.RequestError, match="Connection failed"):
                await get("https://example.com")

    async def test_timeout_error_propagation(self):
        """Test that timeout errors are properly propagated."""
        with patch(
            "rehttpx.client.api.request",
            side_effect=httpx.TimeoutException("Request timed out"),
        ):
            with pytest.raises(httpx.TimeoutException, match="Request timed out"):
                await post("https://example.com")

    async def test_http_error_propagation(self):
        """Test that HTTP errors are properly propagated."""
        with patch(
            "rehttpx.client.api.request",
            side_effect=httpx.HTTPStatusError(
                "404 Not Found", request=Mock(), response=Mock()
            ),
        ):
            with pytest.raises(httpx.HTTPStatusError):
                await put("https://example.com")


class TestAPIIntegration:
    """Integration tests for API functions."""

    async def test_api_functions_use_reclient(self):
        """Test that API functions create and use ReClient instances."""
        mock_response = Mock(spec=Response)
        mock_response.status_code = 200

        with patch.object(ReClient, "__init__", return_value=None) as mock_init:
            with patch.object(
                ReClient, "__aenter__", return_value=Mock(spec=ReClient)
            ) as mock_aenter:
                with patch.object(
                    ReClient, "__aexit__", return_value=None
                ) as mock_aexit:
                    mock_client = Mock(spec=ReClient)
                    mock_client.request = AsyncMock(return_value=mock_response)
                    mock_aenter.return_value = mock_client

                    # Test each API function
                    await get("https://example.com")
                    await post("https://example.com")
                    await put("https://example.com")
                    await _patch("https://example.com")
                    await delete("https://example.com")
                    await head("https://example.com")
                    await options("https://example.com")

                    # Each function should have created a ReClient instance
                    assert mock_init.call_count == 7
                    assert mock_aenter.call_count == 7
                    assert mock_aexit.call_count == 7

    async def test_api_functions_with_different_parameters(self):
        """Test API functions with various parameter combinations."""
        mock_response = Mock(spec=Response)
        mock_client = Mock(spec=ReClient)
        mock_client.request = AsyncMock(return_value=mock_response)

        with patch.object(ReClient, "__aenter__", return_value=mock_client):
            with patch.object(ReClient, "__aexit__", return_value=None):
                # Test different parameter combinations
                await get("https://example.com", params={"q": "test"})
                await post("https://example.com", json={"data": "value"})
                await put("https://example.com", data={"form": "data"})
                await _patch("https://example.com", json={"update": "value"})
                await delete("https://example.com", params={"force": True})
                await head(
                    "https://example.com", headers={"Accept": "application/json"}
                )
                await options("https://example.com", timeout=10.0)

                # All requests should have been made
                assert mock_client.request.call_count == 7


class TestAPIDocumentation:
    """Test API function docstrings and help."""

    def test_function_docstrings(self):
        """Test that all API functions have proper docstrings."""
        api_functions = [request, get, post, put, patch, delete, head, options]

        for func in api_functions:
            assert func.__doc__ is not None, f"{func.__name__} should have a docstring"
            assert len(func.__doc__.strip()) > 0, (
                f"{func.__name__} docstring should not be empty"
            )

    def test_function_signatures(self):
        """Test that functions have expected signatures."""
        import inspect

        # Test that method-specific functions have correct method parameter handling
        get_sig = inspect.signature(get)
        post_sig = inspect.signature(post)

        # GET should not have body parameters
        get_params = list(get_sig.parameters.keys())
        body_params = ["data", "files", "json", "model", "content"]
        for param in body_params:
            assert param not in get_params

        # POST should have body parameters
        post_params = list(post_sig.parameters.keys())
        for param in body_params:
            assert param in post_params

    def test_all_exports(self):
        """Test that __all__ contains all expected functions."""
        from rehttpx.client.api import __all__

        expected_functions = [
            "delete",
            "get",
            "head",
            "options",
            "patch",
            "post",
            "put",
            "request",
        ]

        assert sorted(__all__) == sorted(expected_functions)
