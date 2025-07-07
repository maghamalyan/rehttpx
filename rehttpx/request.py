"""Enhanced HTTP request class with advanced features and middleware support.

This module provides the :class:`Request` class, an enhanced version of httpx.Request
that adds support for retry policies, caching, rate limiting, automatic serialization,
request correlation, and URL templating. It serves as the foundation for all HTTP
requests in the Rehttpx library.

Key Features
-------------
* **Middleware integration** - Built-in support for retry, cache, and rate limiting
* **Request correlation** - Automatic UUID generation and logging context
* **Model serialization** - Automatic conversion of Python objects to JSON
* **URL templating** - Dynamic URL parameter substitution
* **Configuration per request** - Individual retry, cache, and rate limit settings
* **Full httpx compatibility** - Extends httpx.Request with additional features
* **Type safety** - Comprehensive type hints for all parameters

Quick Start
-----------
Basic request creation::

    >>> from rehttpx.request import Request
    >>>
    >>> request = Request("GET", "https://api.example.com/users")
    >>> print(request.id)  # Automatic UUID generation
    UUID('12345678-1234-5678-9abc-123456789abc')

Request with retry configuration::

    >>> from rehttpx.retry.config import RetryConfig
    >>>
    >>> retry_config = RetryConfig(max_retries=3, backoff_factor=2.0)
    >>> request = Request(
    ...     "POST",
    ...     "https://api.example.com/data",
    ...     retry=retry_config,
    ...     json={"key": "value"}
    ... )

Model serialization::

    >>> from dataclasses import dataclass
    >>>
    >>> @dataclass
    ... class User:
    ...     name: str
    ...     email: str
    >>>
    >>> user = User(name="Alice", email="alice@example.com")
    >>> request = Request("POST", "https://api.example.com/users", model=user)
    >>> # Automatically serialized to JSON

URL templating::

    >>> request = Request(
    ...     "GET",
    ...     "https://api.example.com/users/{user_id}/posts/{post_id}",
    ...     url_params={"user_id": 123, "post_id": 456}
    ... )
    >>> str(request.url)
    'https://api.example.com/users/123/posts/456'

Comprehensive configuration::

    >>> from rehttpx.cache.config import CacheConfig
    >>> from rehttpx.rate_limit.config import RateLimitConfig
    >>>
    >>> request = Request(
    ...     "GET",
    ...     "https://api.example.com/data",
    ...     retry=RetryConfig(max_retries=5),
    ...     cache=CacheConfig(ttl=300),
    ...     rate_limit=RateLimitConfig(requests_per_second=10),
    ...     headers={"Authorization": "Bearer token"},
    ...     params={"limit": 100}
    ... )

Components
----------
* :class:`Request` - Enhanced HTTP request with middleware and correlation support
* :type:`URL_PARAMS` - Type alias for URL parameter mapping
"""

from __future__ import annotations

import typing
import uuid
from urllib.parse import quote

import httpx
from httpx import URL
from httpx._types import (
    AsyncByteStream,
    CookieTypes,
    HeaderTypes,
    QueryParamTypes,
    RequestContent,
    RequestData,
    RequestExtensions,
    RequestFiles,
    SyncByteStream,
)

from .logging import set_request_id
from .retry.config import RetryConfig
from .cache.config import CacheConfig
from .rate_limit.config import RateLimitConfig
from .serialization.serialization import serialize

URL_PARAMS = typing.Mapping[str, str | int | float]


class Request(httpx.Request):
    """Enhanced HTTP request class with middleware support and request correlation.

    This class extends httpx.Request to provide additional functionality for
    retry policies, caching, rate limiting, model serialization, and request
    correlation. Each request gets a unique UUID for tracing and logging.

    The class maintains full compatibility with httpx.Request while adding
    powerful features for building robust HTTP clients with advanced middleware
    capabilities and automatic request correlation.

    Key Features:
    * **Automatic UUID generation** - Each request gets a unique identifier
    * **Logging correlation** - Request ID is automatically set in logging context
    * **Model serialization** - Automatic conversion of Python objects to JSON
    * **URL templating** - Dynamic parameter substitution in URL paths
    * **Middleware configuration** - Per-request retry, cache, and rate limit settings
    * **Type safety** - Comprehensive type hints for all parameters
    * **httpx compatibility** - Full compatibility with existing httpx code

    Attributes:
        id (uuid.UUID): Unique identifier for request correlation and tracing
        retry (RetryConfig | None): Retry policy configuration for this request
        cache (CacheConfig | None): Cache policy configuration for this request
        rate_limit (RateLimitConfig | None): Rate limiting configuration for this request

    Args:
        method: HTTP method (GET, POST, PUT, DELETE, etc.)
        url: Target URL as string or httpx.URL object
        retry: Retry configuration for handling transient failures
        cache: Cache configuration for response caching
        rate_limit: Rate limiting configuration for request throttling
        url_params: Parameters for URL template substitution
        params: Query parameters to append to the URL
        headers: HTTP headers to include with the request
        cookies: Cookies to include with the request
        content: Raw request body content
        data: Form data for the request body
        files: Files to upload with the request
        json: JSON data to serialize as request body
        model: Python object to serialize as JSON (mutually exclusive with json)
        stream: Streaming request body
        extensions: Additional request extensions

    Raises:
        TypeError: If both json and model parameters are provided

    Examples:
        Basic GET request::

            >>> request = Request("GET", "https://api.example.com/users")
            >>> print(f"Request ID: {request.id}")
            Request ID: 12345678-1234-5678-9abc-123456789abc

        POST with model serialization::

            >>> from dataclasses import dataclass
            >>>
            >>> @dataclass
            ... class CreateUser:
            ...     name: str
            ...     email: str
            >>>
            >>> user_data = CreateUser(name="Bob", email="bob@example.com")
            >>> request = Request("POST", "/api/users", model=user_data)
            >>> # user_data is automatically serialized to JSON

        URL templating with parameters::

            >>> request = Request(
            ...     "GET",
            ...     "/api/users/{user_id}/orders/{order_id}",
            ...     url_params={"user_id": 42, "order_id": "abc123"}
            ... )
            >>> str(request.url)
            '/api/users/42/orders/abc123'

        Request with middleware configuration::

            >>> from rehttpx.retry.config import RetryConfig
            >>> from rehttpx.cache.config import CacheConfig
            >>>
            >>> request = Request(
            ...     "GET",
            ...     "https://api.example.com/data",
            ...     retry=RetryConfig(max_retries=3, backoff_factor=1.5),
            ...     cache=CacheConfig(ttl=600, vary_headers=["Authorization"]),
            ...     headers={"Accept": "application/json"}
            ... )

        Complex request with all features::

            >>> request = Request(
            ...     "PUT",
            ...     "https://api.example.com/users/{id}",
            ...     url_params={"id": 123},
            ...     retry=RetryConfig(max_retries=2),
            ...     cache=CacheConfig(ttl=0),  # Disable caching
            ...     rate_limit=RateLimitConfig(requests_per_second=5),
            ...     headers={"Content-Type": "application/json"},
            ...     json={"name": "Updated Name", "active": True}
            ... )
    """

    id: uuid.UUID

    def __init__(
        self,
        method: str,
        url: URL | str,
        *,
        retry: RetryConfig | None = None,
        cache: CacheConfig | None = None,
        rate_limit: RateLimitConfig | None = None,
        url_params: URL_PARAMS | None = None,
        params: QueryParamTypes | None = None,
        headers: HeaderTypes | None = None,
        cookies: CookieTypes | None = None,
        content: RequestContent | None = None,
        data: RequestData | None = None,
        files: RequestFiles | None = None,
        json: typing.Any | None = None,
        model: typing.Any | None = None,
        stream: SyncByteStream | AsyncByteStream | None = None,
        extensions: RequestExtensions | None = None,
    ) -> None:
        if model is not None and json is not None:
            raise TypeError("Cannot specify both `json` and `model`.")

        if model is not None:
            json = serialize(model)

        if isinstance(url, str):
            url = URL(url)

        if url_params is not None:
            quoted_params = {k: quote(str(v)) for k, v in url_params.items()}
            url = url.copy_with(path=url.path.format(**quoted_params))

        super().__init__(
            method,
            url,
            params=params,
            headers=headers,
            cookies=cookies,
            content=content,
            data=data,
            files=files,
            json=json,
            stream=stream,
            extensions=extensions,
        )
        self.id = uuid.uuid4()

        # Store the ID in the logging context so all subsequent log records
        # during processing of this request are automatically correlated.
        set_request_id(self.id)

        self.retry = retry
        self.cache = cache
        self.rate_limit = rate_limit
