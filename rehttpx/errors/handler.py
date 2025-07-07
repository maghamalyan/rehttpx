"""
HTTP error handling and exception mapping.

This module provides the core error handling logic that converts HTTP responses
and transport exceptions into Rehttpx's rich exception hierarchy.

Key Functions
-------------
* :func:`handle_response` - Maps HTTP status codes to specific exceptions
* :func:`handle_exception` - Converts transport errors to Rehttpx exceptions

These functions are used internally by :class:`rehttpx.ReClient` to provide
consistent, typed error handling across all HTTP operations.

Example usage::

    >>> from rehttpx.errors.handler import handle_response
    >>> # This is typically called internally by ReClient
    >>> handle_response(response)  # Raises NotFoundError for 404, etc.
"""

from typing import Type, TYPE_CHECKING, Dict, Any

import httpx

from .exceptions import (
    # Base exceptions
    HTTPError,
    ClientError,
    ServerError,
    RedirectionError,
    NetworkError,
    MultipleChoicesError,
    MovedPermanentlyError,
    FoundError,
    SeeOtherError,
    NotModifiedError,
    TemporaryRedirectError,
    PermanentRedirectError,
    BadRequestError,
    UnauthorizedError,
    ForbiddenError,
    NotFoundError,
    MethodNotAllowedError,
    NotAcceptableError,
    ProxyAuthenticationRequiredError,
    RequestTimeoutClientError,
    ConflictError,
    GoneError,
    LengthRequiredError,
    PreconditionFailedError,
    PayloadTooLargeError,
    UriTooLongError,
    UnsupportedMediaTypeError,
    RangeNotSatisfiableError,
    ExpectationFailedError,
    UnprocessableEntityError,
    LockedError,
    TooEarlyError,
    UpgradeRequiredError,
    PreconditionRequiredError,
    RateLimitError,
    RequestHeaderFieldsTooLargeError,
    UnavailableForLegalReasonsError,
    InternalServerError,
    BadGatewayError,
    ServiceUnavailableError,
    GatewayTimeoutError,
    HttpVersionNotSupportedError,
    ConnectTimeoutError,
    ReadTimeoutError,
    WriteTimeoutError,
    RequestTimeoutError,
    HttpConnectionError,
    ReadError,
    WriteError,
    CloseError,
)

if TYPE_CHECKING:
    from rehttpx.request import Request
    from rehttpx.response import Response


def handle_response(response: "Response") -> None:
    """
    Check a response for HTTP errors and raise appropriate exceptions.

    This method examines the HTTP status code in the response and raises
    the most specific exception type for that code, such as NotFoundError
    for 404 responses or InternalServerError for 500 responses.

    Args:
        response: The HTTP response to check

    Raises:
        HTTPError: If the response indicates an error (non-2xx status code)

    Returns:
        None: If the response was successful (2xx status code)
    """
    if response.is_success:
        return

    # Convert httpx.URL to string for Pydantic validation
    req = response.request

    message = f"{response.status_code} {response.reason_phrase} for url: {response.request.url}"
    exception_cls: type[HTTPError] = HTTPError  # Default

    status_code = response.status_code

    # 3xx Redirection handling
    if 300 <= status_code < 400:
        if status_code == 300:
            exception_cls = MultipleChoicesError
        elif status_code == 301:
            exception_cls = MovedPermanentlyError
        elif status_code == 302:
            exception_cls = FoundError
        elif status_code == 303:
            exception_cls = SeeOtherError
        elif status_code == 304:
            exception_cls = NotModifiedError
        elif status_code == 307:
            exception_cls = TemporaryRedirectError
        elif status_code == 308:
            exception_cls = PermanentRedirectError
        else:
            # Generic redirection error for other 3xx statuses
            exception_cls = RedirectionError

    # 4xx Client errors
    elif response.is_client_error:
        if status_code == 400:
            exception_cls = BadRequestError
        elif status_code == 401:
            exception_cls = UnauthorizedError
        elif status_code == 403:
            exception_cls = ForbiddenError
        elif status_code == 404:
            exception_cls = NotFoundError
        elif status_code == 405:
            exception_cls = MethodNotAllowedError
        elif status_code == 406:
            exception_cls = NotAcceptableError
        elif status_code == 407:
            exception_cls = ProxyAuthenticationRequiredError
        elif status_code == 408:
            exception_cls = RequestTimeoutClientError
        elif status_code == 409:
            exception_cls = ConflictError
        elif status_code == 410:
            exception_cls = GoneError
        elif status_code == 411:
            exception_cls = LengthRequiredError
        elif status_code == 412:
            exception_cls = PreconditionFailedError
        elif status_code == 413:
            exception_cls = PayloadTooLargeError
        elif status_code == 414:
            exception_cls = UriTooLongError
        elif status_code == 415:
            exception_cls = UnsupportedMediaTypeError
        elif status_code == 416:
            exception_cls = RangeNotSatisfiableError
        elif status_code == 417:
            exception_cls = ExpectationFailedError
        elif status_code == 422:
            exception_cls = UnprocessableEntityError
        elif status_code == 423:
            exception_cls = LockedError
        elif status_code == 425:
            exception_cls = TooEarlyError
        elif status_code == 426:
            exception_cls = UpgradeRequiredError
        elif status_code == 428:
            exception_cls = PreconditionRequiredError
        elif status_code == 429:
            exception_cls = RateLimitError
        elif status_code == 431:
            exception_cls = RequestHeaderFieldsTooLargeError
        elif status_code == 451:
            exception_cls = UnavailableForLegalReasonsError
        else:
            # Generic client error for other 4xx statuses
            exception_cls = ClientError

    # 5xx Server errors
    elif response.is_server_error:
        if status_code == 500:
            exception_cls = InternalServerError
        elif status_code == 502:
            exception_cls = BadGatewayError
        elif status_code == 503:
            exception_cls = ServiceUnavailableError
        elif status_code == 504:
            exception_cls = GatewayTimeoutError
        elif status_code == 505:
            exception_cls = HttpVersionNotSupportedError
        else:
            # Generic server error for other 5xx statuses
            exception_cls = ServerError

    # Raise the determined exception instance
    raise exception_cls(message=message, request=req, response=response)


def handle_exception(request: "Request", exc: Exception) -> HTTPError:
    """
    Convert transport exceptions to our library's exception types using the new hierarchy.
    """
    exception_cls: Type[HTTPError]

    # Map new hierarchy
    if isinstance(exc, httpx.ConnectTimeout):
        exception_cls = ConnectTimeoutError
    elif isinstance(exc, httpx.ReadTimeout):
        exception_cls = ReadTimeoutError
    elif isinstance(exc, httpx.WriteTimeout):
        exception_cls = WriteTimeoutError
    elif isinstance(exc, httpx.PoolTimeout):
        exception_cls = RequestTimeoutError
    elif isinstance(exc, httpx.TimeoutException):
        exception_cls = RequestTimeoutError
    elif isinstance(exc, httpx.ConnectError):
        exception_cls = HttpConnectionError
    elif isinstance(exc, httpx.ReadError):
        exception_cls = ReadError
    elif isinstance(exc, httpx.WriteError):
        exception_cls = WriteError
    elif isinstance(exc, httpx.CloseError):
        exception_cls = CloseError
    elif isinstance(exc, httpx.NetworkError):
        exception_cls = NetworkError
    elif isinstance(exc, HTTPError):
        return exc
    else:
        exception_cls = HTTPError
    kwargs: Dict[str, Any] = {"message": str(exc)}

    return exception_cls(request=request, original_error=exc, response=None, **kwargs)
