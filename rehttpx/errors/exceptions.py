"""
Rehttpx exception classes with enhanced context and retry logic.

This module defines the complete exception hierarchy used throughout Rehttpx,
maintaining compatibility with httpx while adding production-ready features:

* **Rich context**: Every exception carries request, response, and cause info
* **Retry detection**: Built-in ``is_retryable()`` logic for resilient clients
* **Status mapping**: Specific exception types for each HTTP status code
* **Middleware integration**: Custom errors for caching, rate limiting, etc.

The hierarchy mirrors httpx's structure while extending it with Rehttpx-specific
functionality. All exceptions inherit from :class:`HTTPError` as the base class.
"""

from __future__ import annotations
import typing
from typing import Any, Dict, Optional

import httpx

if typing.TYPE_CHECKING:
    from rehttpx.request import Request
    from rehttpx.response import Response

__all__ = [
    "HTTPError",
    "RequestError",
    "TransportError",
    "TimeoutException",
    "ConnectTimeout",
    "ReadTimeout",
    "WriteTimeout",
    "PoolTimeout",
    "NetworkError",
    "ConnectError",
    "ReadError",
    "WriteError",
    "CloseError",
    "ProtocolError",
    "LocalProtocolError",
    "RemoteProtocolError",
    "ProxyError",
    "UnsupportedProtocol",
    "DecodingError",
    "TooManyRedirects",
    "HTTPStatusError",
    "InvalidURL",
    "CookieConflict",
    "StreamError",
    "StreamConsumed",
    "StreamClosed",
    "ResponseNotRead",
    "RequestNotRead",
    # rehttpx specific aliases and extensions
    "HttpConnectionError",
    "SSLError",
    "RedirectionError",
    "MultipleChoicesError",
    "MovedPermanentlyError",
    "FoundError",
    "SeeOtherError",
    "NotModifiedError",
    "TemporaryRedirectError",
    "PermanentRedirectError",
    "ClientError",
    "ConfigurationError",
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
    "ServerError",
    "InternalServerError",
    "BadGatewayError",
    "ServiceUnavailableError",
    "GatewayTimeoutError",
    "HttpVersionNotSupportedError",
    "TokenBucketError",
    "ValidationError",
    "CacheError",
    "RetryLimitExceeded",
    # Original rehttpx timeout errors
    "RequestTimeoutError",
    "ConnectTimeoutError",
    "ReadTimeoutError",
    "WriteTimeoutError",
]


# Base HTTPError with rehttpx customizations
class HTTPError(httpx.HTTPError):
    def __init__(
        self,
        message: str,
        *,
        request: Optional[Request] = None,
        response: Optional[Response] = None,
        original_error: Optional[Exception] = None,
        details: Optional[Dict[str, Any]] = None,
    ):
        super().__init__(message)
        self.message = message
        self._request = request
        self._response = response
        self.original_error = original_error
        if original_error:
            self.__cause__ = original_error
        self.details = details or {}
        self.status_code = response.status_code if response else None

    @property  # type: ignore
    def request(self) -> Request:  # type: ignore
        if self._request is None:
            raise RuntimeError("The .request property has not been set.")
        return self._request  # type: ignore

    @request.setter
    def request(self, request: Request) -> None:
        self._request = request

    @property
    def response(self) -> Response | None:
        return self._response

    @response.setter
    def response(self, response: Response) -> None:
        self._response = response

    def is_retryable(self) -> bool:
        return True

    def __str__(self) -> str:
        parts = [self.message]
        if self.status_code:
            parts.append(f"Status: {self.status_code}")
        if self._request:
            parts.append(f"URL: {self.request.url}")
        if self.details:
            parts.append(
                f"Details: {', '.join(f'{k}={v}' for k, v in self.details.items())}"
            )
        if self.original_error:
            parts.append(
                f"Original error: {type(self.original_error).__name__}: {self.original_error}"
            )
        return " | ".join(parts)


# httpx hierarchy structure
class RequestError(HTTPError, httpx.RequestError):
    pass


class TransportError(RequestError, httpx.TransportError):
    pass


class TimeoutException(TransportError, httpx.TimeoutException):
    pass


class ConnectTimeout(TimeoutException, httpx.ConnectTimeout):
    pass


class ReadTimeout(TimeoutException, httpx.ReadTimeout):
    pass


class WriteTimeout(TimeoutException, httpx.WriteTimeout):
    pass


class PoolTimeout(TimeoutException, httpx.PoolTimeout):
    pass


class NetworkError(TransportError, httpx.NetworkError):
    pass


class ConnectError(NetworkError, httpx.ConnectError):
    pass


class ReadError(NetworkError, httpx.ReadError):
    pass


class WriteError(NetworkError, httpx.WriteError):
    pass


class CloseError(NetworkError, httpx.CloseError):
    pass


class ProtocolError(TransportError, httpx.ProtocolError):
    pass


class LocalProtocolError(ProtocolError, httpx.LocalProtocolError):
    pass


class RemoteProtocolError(ProtocolError, httpx.RemoteProtocolError):
    pass


class ProxyError(TransportError, httpx.ProxyError):
    pass


class UnsupportedProtocol(TransportError, httpx.UnsupportedProtocol):
    pass


class DecodingError(RequestError, httpx.DecodingError):
    pass


class HTTPStatusError(httpx.HTTPStatusError, HTTPError):  # type: ignore
    pass


class InvalidURL(httpx.InvalidURL, HTTPError):
    pass


class CookieConflict(httpx.CookieConflict):
    pass


class StreamError(httpx.StreamError):
    pass


class StreamConsumed(StreamError, httpx.StreamConsumed):
    pass


class StreamClosed(StreamError, httpx.StreamClosed):
    pass


class ResponseNotRead(StreamError, httpx.ResponseNotRead):
    pass


class RequestNotRead(StreamError, httpx.RequestNotRead):
    pass


# Keep original rehttpx errors, but have them inherit from the new hierarchy
class RequestTimeoutError(TimeoutException):
    def __init__(self, message: str = "Request timed out", **kwargs):
        super().__init__(message, **kwargs)


class ConnectTimeoutError(ConnectTimeout, RequestTimeoutError):
    def __init__(self, message: str = "Connection timed out", **kwargs):
        super().__init__(message, **kwargs)


class ReadTimeoutError(ReadTimeout, RequestTimeoutError):
    def __init__(self, message: str = "Read timed out", **kwargs):
        super().__init__(message, **kwargs)


class WriteTimeoutError(WriteTimeout, RequestTimeoutError):
    def __init__(self, message: str = "Write timed out", **kwargs):
        super().__init__(message, **kwargs)


class HttpConnectionError(ConnectError):
    def __init__(self, message: str = "Connection error", **kwargs):
        super().__init__(message, **kwargs)


class SSLError(HttpConnectionError):
    def __init__(self, message: str = "SSL error", **kwargs):
        super().__init__(message, **kwargs)

    def is_retryable(self) -> bool:
        return False


class RedirectionError(HTTPStatusError):
    def __init__(self, message: str = "Redirection Error", **kwargs):
        super().__init__(message, **kwargs)


class MultipleChoicesError(RedirectionError):
    pass


class MovedPermanentlyError(RedirectionError):
    pass


class FoundError(RedirectionError):
    pass


class SeeOtherError(RedirectionError):
    pass


class NotModifiedError(RedirectionError):
    pass


class TemporaryRedirectError(RedirectionError):
    pass


class PermanentRedirectError(RedirectionError):
    pass


class ClientError(HTTPStatusError):
    def __init__(self, message: str = "Client Error", **kwargs):
        super().__init__(message, **kwargs)

    def is_retryable(self) -> bool:
        return False


class ConfigurationError(HTTPError):
    def __init__(self, message: str = "Configuration error", **kwargs):
        super().__init__(message, **kwargs)


class BadRequestError(ClientError):
    pass


class UnauthorizedError(ClientError):
    pass


class ForbiddenError(ClientError):
    pass


class NotFoundError(ClientError):
    pass


class MethodNotAllowedError(ClientError):
    pass


class NotAcceptableError(ClientError):
    pass


class ProxyAuthenticationRequiredError(ClientError):
    pass


class RequestTimeoutClientError(ClientError):  # 408
    pass


class ConflictError(ClientError):
    pass


class GoneError(ClientError):
    pass


class LengthRequiredError(ClientError):
    pass


class PreconditionFailedError(ClientError):
    pass


class PayloadTooLargeError(ClientError):
    pass


class UriTooLongError(ClientError):
    pass


class UnsupportedMediaTypeError(ClientError):
    pass


class RangeNotSatisfiableError(ClientError):
    pass


class ExpectationFailedError(ClientError):
    pass


class UnprocessableEntityError(ClientError):
    pass


class LockedError(ClientError):
    def is_retryable(self) -> bool:
        return True


class TooEarlyError(ClientError):
    def is_retryable(self) -> bool:
        return True


class UpgradeRequiredError(ClientError):
    pass


class PreconditionRequiredError(ClientError):
    pass


class RateLimitError(ClientError):  # 429
    def __init__(self, message: str = "Rate Limit Exceeded", **kwargs):
        super().__init__(message, **kwargs)

    def is_retryable(self) -> bool:
        return True


class RequestHeaderFieldsTooLargeError(ClientError):
    pass


class UnavailableForLegalReasonsError(ClientError):
    pass


class ServerError(HTTPStatusError):
    def __init__(self, message: str = "Server Error", **kwargs):
        super().__init__(message, **kwargs)

    def is_retryable(self) -> bool:
        return True


class InternalServerError(ServerError):
    pass


class BadGatewayError(ServerError):
    pass


class ServiceUnavailableError(ServerError):
    pass


class GatewayTimeoutError(ServerError):
    pass


class HttpVersionNotSupportedError(ServerError):
    def is_retryable(self) -> bool:
        return False


class TooManyRedirects(RequestError, httpx.TooManyRedirects):
    def __init__(self, message: str = "Too many redirects", **kwargs):
        super().__init__(message, **kwargs)

    def is_retryable(self) -> bool:
        return True


class RetryLimitExceeded(RequestError):
    def __init__(self, message: str = "Retry limit exceeded", **kwargs):
        super().__init__(message, **kwargs)

    def is_retryable(self) -> bool:
        return False


class TokenBucketError(Exception):
    def __init__(
        self,
        message: str = "Token bucket rate limit exceeded",
        wait_time: Optional[float] = None,
        bucket_name: Optional[str] = None,
        rate: Optional[float] = None,
        max_tokens: Optional[int] = None,
        **kwargs,
    ):
        super().__init__(message)
        self.wait_time, self.bucket_name, self.rate, self.max_tokens = (
            wait_time,
            bucket_name,
            rate,
            max_tokens,
        )


class ValidationError(HTTPError):
    def __init__(self, message: str = "Response validation error", **kwargs):
        super().__init__(message, **kwargs)
        self.model_name = None
        if (
            "details" in kwargs
            and isinstance(kwargs["details"], dict)
            and self.message
            and "Failed to parse response into" in self.message
        ):
            self.model_name = (
                self.message.split("Failed to parse response into")[1]
                .split(":")[0]
                .strip()
            )

    def is_retryable(self) -> bool:
        return False

    def get_validation_errors(self):
        return self.details.get("validation_errors", [])

    def get_content_preview(self) -> str:
        return self.details.get("content_preview", "")


class CacheError(HTTPError):
    def __init__(self, message: str = "Cache operation failed", **kwargs):
        super().__init__(message, **kwargs)

    def is_retryable(self) -> bool:
        return True
