from __future__ import annotations

import datetime
import typing

import httpx

from ..errors.handler import handle_response
from ..serialization.serialization import deserialize, ModelType

if typing.TYPE_CHECKING:
    from .request import Request


class Response:
    """
    A custom Response class that wraps httpx.Response.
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
        handle_response(self)
        return self

    def json(self, **kwargs: typing.Any) -> typing.Any:
        return self._response.json(**kwargs)

    def to_model(self, model: typing.Type[ModelType]) -> ModelType:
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
