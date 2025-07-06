from __future__ import annotations

import typing
import uuid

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

from rehttpx import RetryConfig, CacheConfig, RateLimitConfig


class Request(httpx.Request):
    """
    A custom Request class that extends httpx.Request.
    This class can be used to add custom behavior to requests.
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
        params: QueryParamTypes | None = None,
        headers: HeaderTypes | None = None,
        cookies: CookieTypes | None = None,
        content: RequestContent | None = None,
        data: RequestData | None = None,
        files: RequestFiles | None = None,
        json: typing.Any | None = None,
        stream: SyncByteStream | AsyncByteStream | None = None,
        extensions: RequestExtensions | None = None,
    ) -> None:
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
        self.retry = retry
        self.cache = cache
        self.rate_limit = rate_limit
