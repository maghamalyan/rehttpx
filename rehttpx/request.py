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

from .logging import set_request_id
from .retry.config import RetryConfig
from .cache.config import CacheConfig
from .rate_limit.config import RateLimitConfig
from .serialization.serialization import serialize

URL_PARAMS = typing.Mapping[str, str | int | float]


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
            url = url.copy_with(path=url.path.format(**url_params))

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
