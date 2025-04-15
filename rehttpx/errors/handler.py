"""
Error handling logic for HTTP requests and responses.

This module provides the central error handling logic for the rehttpx library,
with a focus on translating HTTP status codes and transport exceptions into
a rich hierarchy of typed exceptions. The ErrorHandler class serves as the
main component that:

- Maps HTTP status codes to specific exception types
- Converts low-level httpx exceptions into library exception hierarchy
- Normalizes error information for consistent handling
- Adds context to errors for better debugging
- Enables standardized error handling throughout the library
"""

from typing import Type, Dict, Any

import httpx

from httpx import (
    ConnectError,
    ConnectTimeout,
    PoolTimeout,
    ReadError,
    ReadTimeout,
    WriteError,
    WriteTimeout,
    CloseError,
)

from .exceptions import (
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
    # 5xx Server errors
    InternalServerError,
    BadGatewayError,
    ServiceUnavailableError,
    GatewayTimeoutError,
    HttpVersionNotSupportedError,
    # Network and timeout exceptions
    ConnectTimeoutError,
    ReadTimeoutError,
    WriteTimeoutError,
    RequestTimeoutError,
    HttpConnectionError,
    # Simplified models for error handling
)
from . import SimpleRequest, SimpleResponse
from ..client.request import Request
from ..client.response import Response


class ErrorHandler:
    """
    Centralized error handling for HTTP requests and responses.

    This class translates HTTP status codes and transport exceptions into
    typed exception classes that provide more context and can be caught
    specifically based on the type of error.

    Features:
    - Maps HTTP status codes to specific exception types (400 -> BadRequestError, etc.)
    - Converts low-level httpx exceptions into library exception hierarchy
    - Preserves context about the request and response in the exceptions
    - Creates informative error messages with full context

    The class is designed to be extensible for custom error handling
    strategies by subclassing.
    """

    def handle_response(self, response: Response) -> None:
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
        req = SimpleRequest(method=response.request.method, url=response.request.url)
        resp = SimpleResponse(
            status_code=response.status_code, content=response.content
        )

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
        raise exception_cls(message=message, request=req, response=resp)

    def handle_exception(self, request: Request, exc: Exception) -> HTTPError:
        """
        Convert httpx transport exceptions to our library's exception types.

        This method maps low-level httpx exceptions like ConnectTimeout or
        ReadError to the library's exception types, preserving the context
        and providing a consistent exception hierarchy.

        Args:
            request: The request that was being executed when the exception occurred
            exc: The original exception raised by httpx or another component

        Returns:
            An instance of the appropriate HTTPError subclass that wraps the
            original exception and provides additional context
        """
        # Convert httpx.URL to string for SimpleRequest compatibility
        simple_request = SimpleRequest(
            method=request.method,
            url=str(request.url),  # type: ignore[arg-type]
        )

        exception_cls: Type[HTTPError]
        kwargs: Dict[str, Any] = {}  # Initialize kwargs as empty dict

        # Check specific exceptions first, then more general ones
        if isinstance(exc, ConnectTimeout):
            exception_cls = ConnectTimeoutError
        elif isinstance(exc, ReadTimeout):
            exception_cls = ReadTimeoutError
        elif isinstance(exc, WriteTimeout):
            exception_cls = WriteTimeoutError
        elif isinstance(exc, PoolTimeout):
            # PoolTimeout might map best to a general RequestTimeoutError
            exception_cls = RequestTimeoutError
        elif isinstance(
            exc, httpx.TimeoutException
        ):  # General Timeout after specific ones
            exception_cls = RequestTimeoutError
        elif isinstance(exc, ConnectError):
            # Includes various connection issues like DNS lookup failures, refused connections
            exception_cls = HttpConnectionError
        elif (
            isinstance(exc, ReadError)
            or isinstance(exc, WriteError)
            or isinstance(exc, CloseError)
        ):
            # Map various stream errors to a general NetworkError
            exception_cls = NetworkError
        elif isinstance(
            exc, httpx.NetworkError
        ):  # Add check for base httpx.NetworkError
            exception_cls = NetworkError
        elif isinstance(exc, HTTPError):  # Checks for rehttpx.HTTPError
            # Return the original library exception if it's already one of ours
            return exc
        else:
            # Default to a generic HTTPError for unhandled exceptions
            exception_cls = HTTPError
            kwargs = {"message": str(exc)}  # Populate kwargs only for generic case

        # Instantiate the specific exception class
        return exception_cls(
            request=simple_request, original_error=exc, response=None, **kwargs
        )
