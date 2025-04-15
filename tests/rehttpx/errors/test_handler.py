import pytest
import httpx

from rehttpx.errors.handler import ErrorHandler
from rehttpx.errors.exceptions import (
    # Base exceptions
    HTTPError,
    ClientError,
    ServerError,
    RedirectionError,
    NetworkError,
    # 3xx Redirection errors
    MultipleChoicesError,
    MovedPermanentlyError,
    FoundError,
    SeeOtherError,
    NotModifiedError,
    TemporaryRedirectError,
    PermanentRedirectError,
    # 4xx Client errors
    BadRequestError,
    UnauthorizedError,
    ForbiddenError,
    NotFoundError,
    MethodNotAllowedError,
    NotAcceptableError,
    ConflictError,
    GoneError,
    PreconditionFailedError,
    PayloadTooLargeError,
    UnsupportedMediaTypeError,
    UnprocessableEntityError,
    RateLimitError,
    UnavailableForLegalReasonsError,
    # 5xx Server errors
    InternalServerError,
    BadGatewayError,
    ServiceUnavailableError,
    GatewayTimeoutError,
    HttpVersionNotSupportedError,
    # Network and timeout exceptions
    RequestTimeoutError,
    ConnectTimeoutError,
    ReadTimeoutError,
    WriteTimeoutError,
    HttpConnectionError,
    # Simplified models for error handling
)
from rehttpx.errors import SimpleRequest, SimpleResponse
from rehttpx.client import Response, Request

# --- Fixtures ---


@pytest.fixture
def error_handler():
    return ErrorHandler()


@pytest.fixture
def sample_request():
    # Use string for URL as expected by httpx.Request
    return Request(method="GET", url="http://example.com")


@pytest.mark.parametrize(
    "status_code, expected_exception_type",
    [
        # Success cases
        (200, None),  # Success
        (201, None),  # Success
        (204, None),  # Success
        # 3xx Redirection cases
        (300, MultipleChoicesError),
        (301, MovedPermanentlyError),
        (302, FoundError),
        (303, SeeOtherError),
        (304, NotModifiedError),
        (307, TemporaryRedirectError),
        (308, PermanentRedirectError),
        (399, RedirectionError),  # Unmapped 3xx
        # 4xx Client error cases
        (400, BadRequestError),
        (401, UnauthorizedError),
        (403, ForbiddenError),
        (404, NotFoundError),
        (405, MethodNotAllowedError),
        (406, NotAcceptableError),
        (409, ConflictError),
        (410, GoneError),
        (412, PreconditionFailedError),
        (413, PayloadTooLargeError),
        (415, UnsupportedMediaTypeError),
        (422, UnprocessableEntityError),
        (429, RateLimitError),
        (451, UnavailableForLegalReasonsError),
        (418, ClientError),  # Unmapped 4xx
        # 5xx Server error cases
        (500, InternalServerError),
        (502, BadGatewayError),
        (503, ServiceUnavailableError),
        (504, GatewayTimeoutError),
        (505, HttpVersionNotSupportedError),
        (501, ServerError),  # Unmapped 5xx
        # Exceptional cases
        (600, HTTPError),  # Unknown range (falls back to base HTTPError)
    ],
)
def test_handle_response(error_handler, status_code, expected_exception_type):
    """Test mapping of response status codes to exceptions."""
    request = Request(method="GET", url="http://example.com")

    # For valid status codes, use the Response model
    if 100 <= status_code < 600:
        response = Response(status_code=status_code, content=b"data", request=request)
    else:
        # For status codes outside the valid range, use SimpleResponse
        response = SimpleResponse(
            status_code=status_code,
            headers={},
            content=b"data",
            request=SimpleRequest(url=str(request.url), method=request.method),
        )

    if expected_exception_type is None:
        # Assert no exception is raised for success codes
        error_handler.handle_response(response)
    else:
        # Assert the correct exception is raised
        with pytest.raises(expected_exception_type) as excinfo:
            error_handler.handle_response(response)

        # Check properties of the raised exception
        assert isinstance(excinfo.value.request, SimpleRequest)
        # Compare string representations, stripping trailing '/' for consistency
        assert str(excinfo.value.request.url).rstrip("/") == str(request.url).rstrip(
            "/"
        )
        assert isinstance(excinfo.value.response, SimpleResponse)
        assert excinfo.value.response.status_code == status_code
        # Check if the default message is present (optional, but good practice)
        assert isinstance(excinfo.value.message, str)
        assert len(excinfo.value.message) > 0


@pytest.mark.parametrize(
    "original_exception, expected_exception_type, expected_message_part",
    [
        (
            httpx.ConnectTimeout("connect timeout"),
            ConnectTimeoutError,
            "Connection timed out",
        ),
        (httpx.ReadTimeout("read timeout"), ReadTimeoutError, "Read timed out"),
        (httpx.WriteTimeout("write timeout"), WriteTimeoutError, "Write timed out"),
        (
            httpx.PoolTimeout("pool timeout"),
            RequestTimeoutError,
            "Request timed out",
        ),  # PoolTimeout maps to RequestTimeoutError
        (
            httpx.TimeoutException("general timeout"),
            RequestTimeoutError,
            "Request timed out",
        ),  # General timeout
        (httpx.ConnectError("connect error"), HttpConnectionError, "Connection error"),
        (
            httpx.ReadError("read error"),
            NetworkError,
            "Network Error",
        ),  # ReadError maps to NetworkError
        (
            httpx.WriteError("write error"),
            NetworkError,
            "Network Error",
        ),  # WriteError maps to NetworkError
        (
            httpx.NetworkError("network error"),
            NetworkError,
            "Network Error",
        ),  # General NetworkError
        # Test case for unknown exceptions mapping to base HTTPError
        (ValueError("Some other error"), HTTPError, "Some other error"),
    ],
)
def test_handle_exception(
    error_handler, original_exception, expected_exception_type, expected_message_part
):
    """Test mapping of various exceptions to HTTPError subclasses."""
    # Mock httpx.Request needed for handle_exception
    mock_httpx_request = httpx.Request(method="GET", url="http://example.com")
    result = error_handler.handle_exception(mock_httpx_request, original_exception)

    assert isinstance(result, expected_exception_type)
    # For base HTTPError on unknown exceptions, message is the original exception string
    if expected_exception_type == HTTPError and not isinstance(
        original_exception, httpx.HTTPError
    ):
        assert result.message == str(original_exception)
    else:
        # For specific types, check if the default message part matches
        assert expected_message_part in result.message

    assert isinstance(result.request, SimpleRequest)
    assert result.original_error == original_exception
