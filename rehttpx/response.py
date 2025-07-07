"""Enhanced HTTP response class with deserialization and error handling.

This module provides the :class:`Response` class, an enhanced wrapper around
httpx.Response that adds automatic model deserialization, enhanced error handling,
and seamless integration with the Rehttpx middleware ecosystem. It maintains full
compatibility with httpx.Response while providing additional convenience methods.

Key Features
-------------
* **Model deserialization** - Automatic conversion of JSON responses to Python objects
* **Enhanced error handling** - Integrated error handling with custom error types
* **Full httpx compatibility** - Complete wrapper maintaining all httpx.Response functionality
* **Streaming support** - Both sync and async streaming capabilities
* **Type safety** - Comprehensive type hints for all methods and properties
* **Request correlation** - Access to original Request with correlation ID
* **Status code helpers** - Convenient boolean properties for response status checking

Quick Start
-----------
Basic response handling::

    >>> from rehttpx import ReClient
    >>>
    >>> async with ReClient() as client:
    ...     response = await client.get("https://api.example.com/users")
    ...     print(f"Status: {response.status_code}")
    ...     print(f"Success: {response.is_success}")
    ...     data = response.json()

Model deserialization::

    >>> from dataclasses import dataclass
    >>> from typing import List
    >>>
    >>> @dataclass
    ... class User:
    ...     id: int
    ...     name: str
    ...     email: str
    >>>
    >>> async with ReClient() as client:
    ...     response = await client.get("https://api.example.com/users/1")
    ...     user = response.to_model(User)  # Automatic deserialization
    ...     print(f"User: {user.name} ({user.email})")

Error handling with raise_for_status::

    >>> try:
    ...     response = await client.get("https://api.example.com/not-found")
    ...     response.raise_for_status()  # Enhanced error handling
    ... except httpx.HTTPStatusError as e:
    ...     print(f"HTTP error: {e.response.status_code}")

Streaming responses::

    >>> async with ReClient() as client:
    ...     async with client.stream("GET", "https://api.example.com/large-data") as response:
    ...         async for chunk in response.aiter_bytes():
    ...             process_chunk(chunk)

Status code checking::

    >>> response = await client.get("https://api.example.com/data")
    >>> if response.is_success:
    ...     data = response.json()
    >>> elif response.is_client_error:
    ...     print("Client error occurred")
    >>> elif response.is_server_error:
    ...     print("Server error occurred")

Components
----------
* :class:`Response` - Enhanced HTTP response with deserialization and error handling
"""

from __future__ import annotations

import datetime
import typing

import httpx

from .errors.handler import handle_response
from .serialization.serialization import deserialize, ModelType

if typing.TYPE_CHECKING:
    from .request import Request


class Response:
    """Enhanced HTTP response wrapper with deserialization and error handling.

    This class wraps httpx.Response to provide additional functionality while
    maintaining full compatibility with the original httpx.Response interface.
    It adds automatic model deserialization, enhanced error handling, and
    seamless integration with Rehttpx middleware features.

    The wrapper provides all httpx.Response properties and methods through
    delegation, ensuring that existing code continues to work while adding
    powerful new capabilities for modern HTTP client applications.

    Key Features:
    * **Model deserialization** - Convert JSON responses to typed Python objects
    * **Enhanced error handling** - Integrated with Rehttpx error handling system
    * **Request correlation** - Access to original Request with correlation ID
    * **Status helpers** - Convenient boolean properties for status checking
    * **Streaming support** - Full sync and async streaming capabilities
    * **httpx compatibility** - Complete interface compatibility
    * **Type safety** - Comprehensive type hints throughout

    Args:
        response: The underlying httpx.Response object to wrap

    Examples:
        Basic response handling::

            >>> response = Response(httpx_response)
            >>> print(f"Status: {response.status_code}")
            >>> print(f"Headers: {response.headers}")
            >>> data = response.json()

        Model deserialization::

            >>> from dataclasses import dataclass
            >>>
            >>> @dataclass
            ... class ApiResponse:
            ...     success: bool
            ...     message: str
            ...     data: dict
            >>>
            >>> api_data = response.to_model(ApiResponse)
            >>> print(f"Success: {api_data.success}")

        Error handling::

            >>> try:
            ...     response.raise_for_status()
            ... except httpx.HTTPStatusError:
            ...     print("Request failed")

        Status checking::

            >>> if response.is_success:
            ...     process_success(response)
            >>> elif response.is_client_error:
            ...     handle_client_error(response)
            >>> elif response.is_server_error:
            ...     handle_server_error(response)

        Streaming data::

            >>> for chunk in response.iter_bytes():
            ...     process_chunk(chunk)
            >>>
            >>> # Async streaming
            >>> async for chunk in response.aiter_bytes():
            ...     await process_chunk_async(chunk)

        Request correlation::

            >>> print(f"Request ID: {response.request.id}")
            >>> print(f"Original URL: {response.request.url}")
    """

    def __init__(self, response: httpx.Response) -> None:
        self._response = response

    @property
    def status_code(self) -> int:
        return self._response.status_code

    @property
    def headers(self) -> httpx.Headers:
        return self._response.headers

    @property
    def request(self) -> Request:
        return self._response.request  # type: ignore

    @property
    def next_request(self) -> Request | None:
        if self._response.next_request is None:
            return None
        return self._response.next_request  # type: ignore

    @property
    def extensions(self) -> dict[str, typing.Any]:
        return self._response.extensions

    @property
    def history(self) -> list[Response]:
        return [Response(r) for r in self._response.history]

    @property
    def is_closed(self) -> bool:
        return self._response.is_closed

    @property
    def is_stream_consumed(self) -> bool:
        return self._response.is_stream_consumed

    @property
    def default_encoding(self) -> str | typing.Callable[[bytes], str]:
        return self._response.default_encoding

    @default_encoding.setter
    def default_encoding(self, value: str | typing.Callable[[bytes], str]) -> None:
        self._response.default_encoding = value

    @property
    def elapsed(self) -> datetime.timedelta:
        return self._response.elapsed

    @elapsed.setter
    def elapsed(self, value: datetime.timedelta) -> None:
        self._response.elapsed = value

    @property
    def http_version(self) -> str:
        return self._response.http_version

    @property
    def reason_phrase(self) -> str:
        return self._response.reason_phrase

    @property
    def url(self) -> httpx.URL:
        return self._response.url

    @property
    def content(self) -> bytes:
        return self._response.content

    @property
    def text(self) -> str:
        return self._response.text

    @property
    def encoding(self) -> str | None:
        return self._response.encoding

    @encoding.setter
    def encoding(self, value: str) -> None:
        self._response.encoding = value

    @property
    def charset_encoding(self) -> str | None:
        return self._response.charset_encoding

    @property
    def is_informational(self) -> bool:
        return self._response.is_informational

    @property
    def is_success(self) -> bool:
        return self._response.is_success

    @property
    def is_redirect(self) -> bool:
        return self._response.is_redirect

    @property
    def is_client_error(self) -> bool:
        return self._response.is_client_error

    @property
    def is_server_error(self) -> bool:
        return self._response.is_server_error

    @property
    def is_error(self) -> bool:
        return self._response.is_error

    @property
    def has_redirect_location(self) -> bool:
        return self._response.has_redirect_location

    @property
    def cookies(self) -> httpx.Cookies:
        return self._response.cookies

    @property
    def links(self) -> dict[str | None, dict[str, str]]:
        return self._response.links

    @property
    def num_bytes_downloaded(self) -> int:
        return self._response.num_bytes_downloaded

    def raise_for_status(self) -> Response:
        """Raise an exception for HTTP error status codes.

        This method uses the enhanced Rehttpx error handling system to
        provide more detailed error information and custom exception types
        based on the response status code and content.

        Returns:
            Self for method chaining if no error occurred.

        Raises:
            HTTPStatusError: For 4xx and 5xx status codes with enhanced error details.

        Example:
            >>> try:
            ...     response.raise_for_status()
            ...     data = response.json()
            ... except httpx.HTTPStatusError as e:
            ...     print(f"HTTP {e.response.status_code}: {e}")
        """
        handle_response(self)
        return self

    def json(self, **kwargs: typing.Any) -> typing.Any:
        """Parse response content as JSON.

        This method delegates to the underlying httpx.Response.json() method
        and supports all the same keyword arguments for JSON parsing customization.

        Args:
            **kwargs: Additional arguments passed to json.loads()

        Returns:
            Parsed JSON data as Python objects (dict, list, etc.)

        Raises:
            JSONDecodeError: If the response content is not valid JSON.

        Example:
            >>> data = response.json()
            >>> # With custom decoder
            >>> data = response.json(parse_float=decimal.Decimal)
        """
        return self._response.json(**kwargs)

    def to_model(self, model: typing.Type[ModelType]) -> ModelType:
        """Deserialize JSON response content to a typed Python object.

        This method automatically converts the JSON response content to the
        specified model type using the Rehttpx serialization system. It supports
        dataclasses, Pydantic models, and other serializable types.

        Args:
            model: The target class type to deserialize to. Must be a dataclass,
                  Pydantic BaseModel, or other supported serializable type.

        Returns:
            An instance of the specified model type populated with response data.

        Raises:
            DeserializationError: If deserialization fails due to invalid data
                                  or unsupported model type.
            JSONDecodeError: If the response content is not valid JSON.

        Examples:
            Deserialize to dataclass::

                >>> from dataclasses import dataclass
                >>>
                >>> @dataclass
                ... class User:
                ...     id: int
                ...     name: str
                ...     email: str
                >>>
                >>> user = response.to_model(User)
                >>> print(f"User ID: {user.id}")

            Deserialize to Pydantic model::

                >>> from pydantic import BaseModel
                >>>
                >>> class ApiResponse(BaseModel):
                ...     success: bool
                ...     data: dict
                ...     message: str = ""
                >>>
                >>> result = response.to_model(ApiResponse)
                >>> if result.success:
                ...     process_data(result.data)
        """
        return deserialize(self.json(), model)

    def read(self) -> bytes:
        return self._response.read()

    def iter_bytes(self, chunk_size: int | None = None) -> typing.Iterator[bytes]:
        yield from self._response.iter_bytes(chunk_size)

    def iter_text(self, chunk_size: int | None = None) -> typing.Iterator[str]:
        yield from self._response.iter_text(chunk_size)

    def iter_lines(self) -> typing.Iterator[str]:
        yield from self._response.iter_lines()

    def iter_raw(self, chunk_size: int | None = None) -> typing.Iterator[bytes]:
        yield from self._response.iter_raw(chunk_size)

    def close(self) -> None:
        self._response.close()

    async def aread(self) -> bytes:
        return await self._response.aread()

    async def aiter_bytes(
        self, chunk_size: int | None = None
    ) -> typing.AsyncIterator[bytes]:
        async for chunk in self._response.aiter_bytes(chunk_size):
            yield chunk

    async def aiter_text(
        self, chunk_size: int | None = None
    ) -> typing.AsyncIterator[str]:
        async for chunk in self._response.aiter_text(chunk_size):
            yield chunk

    async def aiter_lines(self) -> typing.AsyncIterator[str]:
        async for chunk in self._response.aiter_lines():
            yield chunk

    async def aiter_raw(
        self, chunk_size: int | None = None
    ) -> typing.AsyncIterator[bytes]:
        async for chunk in self._response.aiter_raw(chunk_size):
            yield chunk

    async def aclose(self) -> None:
        await self._response.aclose()

    def __repr__(self) -> str:
        return f"<Response [{self.status_code} {self.reason_phrase}]>"
