"""
Error handling infrastructure for the rehttpx library.

This module provides a comprehensive error handling system for HTTP requests,
with a rich hierarchy of exception types that represent different error
conditions. The error system includes:

- Base exception types (HTTPError, NetworkError, etc.)
- Status code specific exceptions (BadRequestError, NotFoundError, etc.)
- Middleware-specific exceptions (CircuitBreakerError, RateLimitError, etc.)
- Error handling and mapping logic via the ErrorHandler class

The exceptions provide rich context about failed requests, including the
original request details, response data, and the underlying cause. They
also include logic for determining if errors are retryable.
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
    CircuitBreakerError,
    CacheError,
    # Other errors
    ValidationError,
    ConfigurationError,
    RetryLimitExceeded,
    TooManyRedirects,
    # Model classes for error handling
)
from .models import SimpleRequest, SimpleResponse
from .handler import ErrorHandler

__all__ = [
    # Error handler
    "ErrorHandler",
    "SimpleResponse",
    "SimpleRequest",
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
    "CircuitBreakerError",
    "CacheError",
    # Other errors
    "ValidationError",
    "ConfigurationError",
    "RetryLimitExceeded",
    "TooManyRedirects",
    # Model classes for error handling
]
