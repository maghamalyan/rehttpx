"""
Rehttpx exception hierarchy and error handling.

This package provides a comprehensive exception system for HTTP operations,
extending httpx's error model with enhanced context and retry logic.

Exception Hierarchy
-------------------
All exceptions inherit from :class:`HTTPError`, which provides:

* Rich context (request, response, original error)
* Retry eligibility detection via ``is_retryable()``
* Structured error details

Key exception categories:

* **Network errors**: :class:`NetworkError`, :class:`ConnectTimeoutError`
* **Client errors (4xx)**: :class:`BadRequestError`, :class:`NotFoundError`
* **Server errors (5xx)**: :class:`InternalServerError`, :class:`BadGatewayError`
* **Middleware errors**: :class:`RateLimitError`, :class:`CacheError`

Usage
-----
Exceptions are automatically raised by :class:`rehttpx.ReClient`::

    >>> from rehttpx import ReClient
    >>> from rehttpx.errors import NotFoundError, ServerError
    >>>
    >>> async with ReClient() as client:
    ...     try:
    ...         response = await client.get("https://api.example.com/missing")
    ...     except NotFoundError as e:
    ...         print(f"Resource not found: {e.request.url}")
    ...         if e.is_retryable():
    ...             print("This error can be retried")

Error handlers can inspect the full context::

    >>> try:
    ...     response = await client.post("https://api.example.com/data")
    ... except HTTPError as e:
    ...     print(f"Status: {e.status_code}")
    ...     print(f"Request: {e.request.method} {e.request.url}")
    ...     if e.response:
    ...         print(f"Response: {e.response.text}")
    ...     if e.original_error:
    ...         print(f"Cause: {e.original_error}")
"""

from .exceptions import (
    # Base exception classes
    HTTPError,
    NetworkError,
    ClientError,
    ServerError,
    RedirectionError,
    # Network and timeout errors
    RequestTimeoutError,
    ConnectTimeoutError,
    ReadTimeoutError,
    WriteTimeoutError,
    HttpConnectionError,
    SSLError,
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
    TokenBucketError,
    # 5xx Server errors
    InternalServerError,
    BadGatewayError,
    ServiceUnavailableError,
    GatewayTimeoutError,
    HttpVersionNotSupportedError,
    # Middleware specific errors
    CacheError,
    # Other errors
    ValidationError,
    ConfigurationError,
    RetryLimitExceeded,
    TooManyRedirects,
    # Model classes for error handling
)
from .handler import handle_exception, handle_response

__all__ = [
    # Error handler
    "handle_exception",
    "handle_response",
    # Base exception classes
    "HTTPError",
    "NetworkError",
    "ClientError",
    "ServerError",
    "RedirectionError",
    # Network and timeout errors
    "RequestTimeoutError",
    "ConnectTimeoutError",
    "ReadTimeoutError",
    "WriteTimeoutError",
    "HttpConnectionError",
    "SSLError",
    # 3xx Redirection errors
    "MultipleChoicesError",
    "MovedPermanentlyError",
    "FoundError",
    "SeeOtherError",
    "NotModifiedError",
    "TemporaryRedirectError",
    "PermanentRedirectError",
    # 4xx Client errors
    "BadRequestError",
    "UnauthorizedError",
    "ForbiddenError",
    "NotFoundError",
    "MethodNotAllowedError",
    "NotAcceptableError",
    "ProxyAuthenticationRequiredError",
    "RequestTimeoutClientError",
    "ConflictError",
    "GoneError",
    "LengthRequiredError",
    "PreconditionFailedError",
    "PayloadTooLargeError",
    "UriTooLongError",
    "UnsupportedMediaTypeError",
    "RangeNotSatisfiableError",
    "ExpectationFailedError",
    "UnprocessableEntityError",
    "LockedError",
    "TooEarlyError",
    "UpgradeRequiredError",
    "PreconditionRequiredError",
    "RateLimitError",
    "RequestHeaderFieldsTooLargeError",
    "UnavailableForLegalReasonsError",
    "TokenBucketError",
    # 5xx Server errors
    "InternalServerError",
    "BadGatewayError",
    "ServiceUnavailableError",
    "GatewayTimeoutError",
    "HttpVersionNotSupportedError",
    # Middleware specific errors
    "CacheError",
    # Other errors
    "ValidationError",
    "ConfigurationError",
    "RetryLimitExceeded",
    "TooManyRedirects",
    # Model classes for error handling
]
