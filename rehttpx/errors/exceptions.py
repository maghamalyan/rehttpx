"""
Exception class hierarchy for the rehttpx library.

This module defines the exception types used throughout the library to represent
different error conditions that can occur during HTTP requests. The exceptions
form a hierarchy with HTTPError as the base class, and more specific exceptions
for different status codes and error conditions.

The exceptions are designed to:
- Provide meaningful error messages with context
- Include information about the request and response
- Support retryability decisions based on configuration
- Properly wrap and preserve original exceptions
- Provide structured access to error details for debugging and logging
"""

from typing import Any, Dict, Optional

from pydantic import BaseModel, HttpUrl

from rehttpx.config import RetryConfig
from rehttpx.models import Request


class SimpleRequest(BaseModel):
    """Simplified request model for error handling."""

    method: str
    url: HttpUrl


class SimpleResponse(BaseModel):
    """Simplified response model for error handling."""

    status_code: int
    content: Optional[bytes] = None
    headers: Dict[str, str] = {}
    request: Optional[SimpleRequest] = None

    model_config = {
        "extra": "allow",  # Allow extra fields
    }

    @property
    def is_success(self) -> bool:
        """Check if response status indicates success (2xx range)."""
        return 200 <= self.status_code < 300

    @property
    def is_client_error(self) -> bool:
        """Check if response status indicates a client error (4xx range)."""
        return 400 <= self.status_code < 500

    @property
    def is_server_error(self) -> bool:
        """Check if response status indicates a server error (5xx range)."""
        return 500 <= self.status_code < 600

    @property
    def reason_phrase(self) -> str:
        """Get the reason phrase for the status code."""
        # Define a mapping for all supported status codes
        STATUS_CODES = {
            # 1xx informational
            100: "Continue",
            101: "Switching Protocols",
            102: "Processing",
            103: "Early Hints",
            # 2xx success
            200: "OK",
            201: "Created",
            202: "Accepted",
            203: "Non-Authoritative Information",
            204: "No Content",
            205: "Reset Content",
            206: "Partial Content",
            207: "Multi-Status",
            208: "Already Reported",
            226: "IM Used",
            # 3xx redirection
            300: "Multiple Choices",
            301: "Moved Permanently",
            302: "Found",
            303: "See Other",
            304: "Not Modified",
            305: "Use Proxy",
            307: "Temporary Redirect",
            308: "Permanent Redirect",
            # 4xx client errors
            400: "Bad Request",
            401: "Unauthorized",
            402: "Payment Required",
            403: "Forbidden",
            404: "Not Found",
            405: "Method Not Allowed",
            406: "Not Acceptable",
            407: "Proxy Authentication Required",
            408: "Request Timeout",
            409: "Conflict",
            410: "Gone",
            411: "Length Required",
            412: "Precondition Failed",
            413: "Payload Too Large",
            414: "URI Too Long",
            415: "Unsupported Media Type",
            416: "Range Not Satisfiable",
            417: "Expectation Failed",
            418: "I'm a teapot",
            421: "Misdirected Request",
            422: "Unprocessable Entity",
            423: "Locked",
            424: "Failed Dependency",
            425: "Too Early",
            426: "Upgrade Required",
            428: "Precondition Required",
            429: "Too Many Requests",
            431: "Request Header Fields Too Large",
            451: "Unavailable For Legal Reasons",
            # 5xx server errors
            500: "Internal Server Error",
            501: "Not Implemented",
            502: "Bad Gateway",
            503: "Service Unavailable",
            504: "Gateway Timeout",
            505: "HTTP Version Not Supported",
            506: "Variant Also Negotiates",
            507: "Insufficient Storage",
            508: "Loop Detected",
            510: "Not Extended",
            511: "Network Authentication Required",
        }

        # Return the specific reason phrase if available, otherwise use generic categories
        if self.status_code in STATUS_CODES:
            return STATUS_CODES[self.status_code]
        else:
            # For uncommon status codes, provide a generic phrase
            if 100 <= self.status_code < 200:
                return "Informational"
            elif 200 <= self.status_code < 300:
                return "Success"
            elif 300 <= self.status_code < 400:
                return "Redirection"
            elif 400 <= self.status_code < 500:
                return "Client Error"
            elif 500 <= self.status_code < 600:
                return "Server Error"
            else:
                return "Unknown Status"


class HTTPError(Exception):
    """
    Base exception for all HTTP client-related errors.

    This class is the parent for all specific HTTP error types in the library.
    It encapsulates information about the failed request, response, and original
    exception that may have triggered it.

    Features:
    - Stores information about the failed request and response
    - Provides retry decision capabilities based on config
    - Includes detailed string representation for debugging
    - Can wrap lower-level exceptions from httpx or other libraries

    All HTTP errors in the library inherit from this class, including network
    errors, client errors (4xx), server errors (5xx), and middleware-specific
    errors.
    """

    def __init__(
        self,
        message: str,
        *,
        request: Optional[SimpleRequest] = None,
        response: Optional[SimpleResponse] = None,
        original_error: Optional[Exception] = None,
        details: Optional[Dict[str, Any]] = None,
    ):
        """
        Initialize an HTTP error.

        Args:
            message: Human-readable error message
            request: Optional simplified request details
            response: Optional simplified response details
            original_error: Optional underlying exception that caused this error
            details: Optional additional key-value details about the error
        """
        super().__init__(message)
        self.message = message
        self.request = request
        self.response = response
        self.original_error = original_error
        # Set the __cause__ for proper exception chaining
        if original_error:
            self.__cause__ = original_error
        self.details = details or {}
        self.status_code = response.status_code if response else None

    def is_retryable(self, config: RetryConfig) -> bool:
        """
        Determine if this error should be retried based on the retry policy.

        This method uses the retry configuration to determine if the request
        that caused this error should be retried. It checks:
        1. If the request method is in the allowed retry methods
        2. If this exception type is in the configured retry_exceptions
        3. If the status code is in the configured retry_statuses

        Args:
            config: The retry configuration to use for the decision

        Returns:
            True if the error is retryable, False otherwise
        """
        if (
            not config or not self.request
        ):  # Cannot retry without config or request context
            return False

        # Check if request method is generally retryable
        if self.request.method not in config.retry_methods:
            return False

        # Check exception type first
        for exc_type in config.retry_exceptions:
            if isinstance(self, exc_type):
                return True  # Exception matches and method is retryable

        # Check status code if it's primarily an HTTP status error
        if self.response and self.status_code in config.retry_statuses:
            return True  # Status matches and method is retryable

        return False  # Default to not retryable

    def __str__(self) -> str:
        """
        Create a detailed string representation of the error.

        The string representation includes the error message, status code,
        URL, any additional details, and information about the original error
        if present.

        Returns:
            A formatted error string with all available details
        """
        parts = [self.message]

        if self.status_code:
            parts.append(f"Status: {self.status_code}")

        if self.request:
            parts.append(f"URL: {self.request.url}")

        if self.details:
            details_str = ", ".join(f"{k}={v}" for k, v in self.details.items())
            parts.append(f"Details: {details_str}")

        if self.original_error:
            # Handle the specific RuntimeError about .elapsed gracefully
            if isinstance(self.original_error, RuntimeError) and ".elapsed" in str(
                self.original_error
            ):
                parts.append(
                    f"Original error: {type(self.original_error).__name__}: Accessing .elapsed before response read/closed"
                )
            else:
                parts.append(
                    f"Original error: {type(self.original_error).__name__}: {self.original_error}"
                )

        return " | ".join(parts)


class NetworkError(HTTPError):
    """Base for errors that occur during network operations."""

    def __init__(self, message: str = "Network Error", **kwargs):
        super().__init__(message, **kwargs)


class RequestTimeoutError(NetworkError):
    """Request timed out."""

    def __init__(self, message: str = "Request timed out", **kwargs):
        super().__init__(message, **kwargs)


class ConnectTimeoutError(RequestTimeoutError):
    """Connection to the server timed out."""

    def __init__(self, message: str = "Connection timed out", **kwargs):
        super().__init__(message, **kwargs)


class ReadTimeoutError(RequestTimeoutError):
    """Reading from the server timed out."""

    def __init__(self, message: str = "Read timed out", **kwargs):
        super().__init__(message, **kwargs)


class WriteTimeoutError(RequestTimeoutError):
    """Writing to the server timed out."""

    def __init__(self, message: str = "Write timed out", **kwargs):
        super().__init__(message, **kwargs)


class HttpConnectionError(NetworkError):
    """Error connecting to the server."""

    def __init__(self, message: str = "Connection error", **kwargs):
        super().__init__(message, **kwargs)


class SSLError(NetworkError):
    """SSL certificate verification failed."""

    def __init__(self, message: str = "SSL error", **kwargs):
        super().__init__(message, **kwargs)


class RedirectionError(HTTPError):
    """Base for 3xx redirection errors."""

    def __init__(self, message: str = "Redirection Error", **kwargs):
        super().__init__(message, **kwargs)


class MultipleChoicesError(RedirectionError):
    """300 Multiple Choices."""

    def __init__(self, message: str = "Multiple Choices", **kwargs):
        super().__init__(message, **kwargs)


class MovedPermanentlyError(RedirectionError):
    """301 Moved Permanently."""

    def __init__(self, message: str = "Moved Permanently", **kwargs):
        super().__init__(message, **kwargs)


class FoundError(RedirectionError):
    """302 Found."""

    def __init__(self, message: str = "Found", **kwargs):
        super().__init__(message, **kwargs)


class SeeOtherError(RedirectionError):
    """303 See Other."""

    def __init__(self, message: str = "See Other", **kwargs):
        super().__init__(message, **kwargs)


class NotModifiedError(RedirectionError):
    """304 Not Modified."""

    def __init__(self, message: str = "Not Modified", **kwargs):
        super().__init__(message, **kwargs)


class TemporaryRedirectError(RedirectionError):
    """307 Temporary Redirect."""

    def __init__(self, message: str = "Temporary Redirect", **kwargs):
        super().__init__(message, **kwargs)


class PermanentRedirectError(RedirectionError):
    """308 Permanent Redirect."""

    def __init__(self, message: str = "Permanent Redirect", **kwargs):
        super().__init__(message, **kwargs)


class ClientError(HTTPError):
    """Base for 4xx client errors."""

    def __init__(self, message: str = "Client Error", **kwargs):
        super().__init__(message, **kwargs)


class ConfigurationError(HTTPError):
    """Indicates an error in client configuration."""

    def __init__(self, message: str = "Configuration error", **kwargs):
        super().__init__(message, **kwargs)


class BadRequestError(ClientError):
    """400 Bad Request."""

    def __init__(self, message: str = "Bad Request", **kwargs):
        super().__init__(message, **kwargs)


class UnauthorizedError(ClientError):
    """401 Unauthorized."""

    def __init__(self, message: str = "Unauthorized", **kwargs):
        super().__init__(message, **kwargs)


class ForbiddenError(ClientError):
    """403 Forbidden."""

    def __init__(self, message: str = "Forbidden", **kwargs):
        super().__init__(message, **kwargs)


class NotFoundError(ClientError):
    """404 Not Found."""

    def __init__(self, message: str = "Not Found", **kwargs):
        super().__init__(message, **kwargs)


class MethodNotAllowedError(ClientError):
    """405 Method Not Allowed."""

    def __init__(self, message: str = "Method Not Allowed", **kwargs):
        super().__init__(message, **kwargs)


class NotAcceptableError(ClientError):
    """406 Not Acceptable."""

    def __init__(self, message: str = "Not Acceptable", **kwargs):
        super().__init__(message, **kwargs)


class ProxyAuthenticationRequiredError(ClientError):
    """407 Proxy Authentication Required."""

    def __init__(self, message: str = "Proxy Authentication Required", **kwargs):
        super().__init__(message, **kwargs)


class RequestTimeoutClientError(ClientError):
    """408 Request Timeout (client-side)."""

    def __init__(self, message: str = "Request Timeout", **kwargs):
        super().__init__(message, **kwargs)


class ConflictError(ClientError):
    """409 Conflict."""

    def __init__(self, message: str = "Conflict", **kwargs):
        super().__init__(message, **kwargs)


class GoneError(ClientError):
    """410 Gone."""

    def __init__(self, message: str = "Gone", **kwargs):
        super().__init__(message, **kwargs)


class LengthRequiredError(ClientError):
    """411 Length Required."""

    def __init__(self, message: str = "Length Required", **kwargs):
        super().__init__(message, **kwargs)


class PreconditionFailedError(ClientError):
    """412 Precondition Failed."""

    def __init__(self, message: str = "Precondition Failed", **kwargs):
        super().__init__(message, **kwargs)


class PayloadTooLargeError(ClientError):
    """413 Payload Too Large."""

    def __init__(self, message: str = "Payload Too Large", **kwargs):
        super().__init__(message, **kwargs)


class UriTooLongError(ClientError):
    """414 URI Too Long."""

    def __init__(self, message: str = "URI Too Long", **kwargs):
        super().__init__(message, **kwargs)


class UnsupportedMediaTypeError(ClientError):
    """415 Unsupported Media Type."""

    def __init__(self, message: str = "Unsupported Media Type", **kwargs):
        super().__init__(message, **kwargs)


class RangeNotSatisfiableError(ClientError):
    """416 Range Not Satisfiable."""

    def __init__(self, message: str = "Range Not Satisfiable", **kwargs):
        super().__init__(message, **kwargs)


class ExpectationFailedError(ClientError):
    """417 Expectation Failed."""

    def __init__(self, message: str = "Expectation Failed", **kwargs):
        super().__init__(message, **kwargs)


class UnprocessableEntityError(ClientError):
    """422 Unprocessable Entity."""

    def __init__(self, message: str = "Unprocessable Entity", **kwargs):
        super().__init__(message, **kwargs)


class LockedError(ClientError):
    """423 Locked."""

    def __init__(self, message: str = "Locked", **kwargs):
        super().__init__(message, **kwargs)


class TooEarlyError(ClientError):
    """425 Too Early."""

    def __init__(self, message: str = "Too Early", **kwargs):
        super().__init__(message, **kwargs)


class UpgradeRequiredError(ClientError):
    """426 Upgrade Required."""

    def __init__(self, message: str = "Upgrade Required", **kwargs):
        super().__init__(message, **kwargs)


class PreconditionRequiredError(ClientError):
    """428 Precondition Required."""

    def __init__(self, message: str = "Precondition Required", **kwargs):
        super().__init__(message, **kwargs)


class RateLimitError(ClientError):
    """429 Too Many Requests."""

    def __init__(self, message: str = "Rate Limit Exceeded", **kwargs):
        super().__init__(message, **kwargs)

    def is_retryable(self, config: Any) -> bool:
        # Rate limit errors are typically retryable if they're in the retry_statuses
        if not config or not self.request:
            return False
        return (
            self.request.method in config.retry_methods
            and self.status_code in config.retry_statuses
        )


class RequestHeaderFieldsTooLargeError(ClientError):
    """431 Request Header Fields Too Large."""

    def __init__(self, message: str = "Request Header Fields Too Large", **kwargs):
        super().__init__(message, **kwargs)


class UnavailableForLegalReasonsError(ClientError):
    """451 Unavailable For Legal Reasons."""

    def __init__(self, message: str = "Unavailable For Legal Reasons", **kwargs):
        super().__init__(message, **kwargs)


class TokenBucketError(RateLimitError):
    """
    Rate limit error from token bucket rate limiter.

    This exception is raised when a request is rejected by the token bucket rate limiter.
    It provides additional context about the rate limit, including the bucket name,
    wait time, rate, and maximum tokens.
    """

    def __init__(
        self,
        message: str = "Token bucket rate limit exceeded",
        wait_time: Optional[float] = None,
        bucket_name: Optional[str] = None,
        rate: Optional[float] = None,
        max_tokens: Optional[int] = None,
        **kwargs,
    ):
        # Add bucket details to the kwargs details
        details = kwargs.get("details", {})
        if wait_time is not None:
            details["wait_time"] = wait_time
        if bucket_name is not None:
            details["bucket_name"] = bucket_name
        if rate is not None:
            details["rate"] = rate
        if max_tokens is not None:
            details["max_tokens"] = max_tokens

        kwargs["details"] = details
        super().__init__(message, **kwargs)

        # Store values as instance attributes for direct access
        self.wait_time = wait_time
        self.bucket_name = bucket_name
        self.rate = rate
        self.max_tokens = max_tokens


class ServerError(HTTPError):
    """Base for 5xx server errors."""

    def __init__(self, message: str = "Server Error", **kwargs):
        super().__init__(message, **kwargs)


class InternalServerError(ServerError):
    """500 Internal Server Error."""

    def __init__(self, message: str = "Internal Server Error", **kwargs):
        super().__init__(message, **kwargs)


class BadGatewayError(ServerError):
    """502 Bad Gateway."""

    def __init__(self, message: str = "Bad Gateway", **kwargs):
        super().__init__(message, **kwargs)


class ServiceUnavailableError(ServerError):
    """503 Service Unavailable."""

    def __init__(self, message: str = "Service Unavailable", **kwargs):
        super().__init__(message, **kwargs)


class GatewayTimeoutError(ServerError):
    """504 Gateway Timeout."""

    def __init__(self, message: str = "Gateway Timeout", **kwargs):
        super().__init__(message, **kwargs)


class HttpVersionNotSupportedError(ServerError):
    """505 HTTP Version Not Supported."""

    def __init__(self, message: str = "HTTP Version Not Supported", **kwargs):
        super().__init__(message, **kwargs)


class CircuitBreakerError(HTTPError):
    """Circuit breaker is open and prevented the request."""

    def __init__(self, message: str = "Circuit breaker is open", **kwargs):
        super().__init__(message, **kwargs)

    def is_retryable(self, config: Any) -> bool:
        return False  # Never retry circuit breaker errors


class ValidationError(HTTPError):
    """
    Error validating response data.

    This exception is raised when response parsing into a model fails, typically
    when the API response doesn't match the expected schema. The class provides
    structured access to validation error details, including specific fields that
    failed validation and content preview.

    The exception includes:
    - The model that failed validation
    - Specific validation errors with locations and messages
    - A preview of the response content
    - The original exception from the parser
    """

    def __init__(self, message: str = "Response validation error", **kwargs):
        super().__init__(message, **kwargs)

        # Add additional context for debugging and display
        self.model_name = None
        if "details" in kwargs and isinstance(kwargs["details"], dict):
            # Get the model name if available
            if self.message and "Failed to parse response into" in self.message:
                self.model_name = (
                    self.message.split("Failed to parse response into")[1]
                    .split(":")[0]
                    .strip()
                )

    def is_retryable(self, config: Any) -> bool:
        return False  # Validation errors are typically not retryable

    def get_validation_errors(self) -> list:
        """
        Get structured validation errors if available.

        Returns:
            A list of validation error details with location, type, and message.
            Returns an empty list if no structured errors are available.
        """
        if isinstance(self.details, dict) and "validation_errors" in self.details:
            return self.details["validation_errors"]
        return []

    def get_content_preview(self) -> str:
        """
        Get a preview of the response content if available.

        Returns:
            A string preview of the response content or an empty string if not available.
        """
        if isinstance(self.details, dict) and "content_preview" in self.details:
            return self.details["content_preview"]
        return ""


class CacheError(HTTPError):
    """Error with cache operations."""

    def __init__(self, message: str = "Cache operation failed", **kwargs):
        super().__init__(message, **kwargs)


class TooManyRedirects(HTTPError):
    """Exception raised when the maximum number of redirects is exceeded."""

    def __init__(self, message: str = "Too many redirects", **kwargs):
        super().__init__(message, **kwargs)

    def is_retryable(self, config: Any) -> bool:
        return False  # Generally not retryable by default


class RetryLimitExceeded(Exception):
    """
    Exception raised when the maximum number of retries has been exceeded.

    This exception captures the context of retry failures, including the original
    request and the underlying error that caused the retries to fail. It preserves
    the original exception as the `__cause__` to maintain the full error chain.
    """

    def __init__(
        self,
        message: str,
        request: Optional[SimpleRequest | Request] = None,
        original_error: Optional[Exception] = None,
    ):
        super().__init__(message)
        self.request = request
        # Set the original error as the cause of this exception
        # This ensures the full error chain is preserved and traceback shows the original error
        if original_error is not None:
            self.__cause__ = original_error
