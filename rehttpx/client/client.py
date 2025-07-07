"""Rehttpx enhanced HTTP client.

The :class:`ReClient` is the main entry point for making HTTP requests with
built-in retry, caching, rate limiting, and middleware support. It wraps
:class:`httpx.AsyncClient` while adding powerful features for production use.

Quick start::

    >>> import asyncio
    >>> from rehttpx import ReClient
    >>>
    >>> async def main():
    ...     async with ReClient() as client:
    ...         response = await client.get("https://httpbin.org/json")
    ...         print(response.json())
    >>>
    >>> asyncio.run(main())
"""

from __future__ import annotations

import ssl
import typing
import uuid
from contextlib import asynccontextmanager
from typing import TypedDict

import httpx
from httpx import (
    URL,
    AsyncClient,
    Cookies,
    Headers,
    Limits,
    Timeout,
    USE_CLIENT_DEFAULT,
    QueryParams,
)
from httpx._client import UseClientDefault
from httpx._config import (
    DEFAULT_LIMITS,
    DEFAULT_MAX_REDIRECTS,
    DEFAULT_TIMEOUT_CONFIG,
    TimeoutTypes,
)
from httpx._transports.base import AsyncBaseTransport
from httpx._types import (
    AuthTypes,
    CertTypes,
    CookieTypes,
    HeaderTypes,
    ProxyTypes,
    QueryParamTypes,
    RequestContent,
    RequestData,
    RequestExtensions,
    RequestFiles,
    URLTypes,
)

from ..request import Request, URL_PARAMS
from ..response import Response
from .. import (
    RetryConfig,
    CacheConfig,
    RateLimitConfig,
    Middleware,
    MiddlewareChain,
    RequestContext,
    CacheMiddleware,
    RateLimitMiddleware,
)
from ..errors.exceptions import RequestError
from ..errors.handler import handle_exception
from ..retry.middleware import RetryMiddleware


class _ReClientDescriptor:
    """Property descriptor that returns a new ReClient with the current instance as parent."""

    def __get__(
        self, obj: "ReClient | None", objtype: type["ReClient"] | None = None
    ) -> "_ReClientDescriptor | ReClient":
        if obj is None:
            # Accessed from class, return the descriptor itself
            return self

        # Accessed from instance, return a child client with obj as parent
        if isinstance(obj, ReClient):
            # Create a new child client with obj as parent
            # Don't pass the client parameter to ensure a new httpx.AsyncClient is created
            child_params = obj._specified_params.copy()
            return ReClient(parent=obj, **child_params)
        else:
            # If accessed from a non-ReClient instance, we can't create a child
            # Return self as-is
            return self


class ClientParams(TypedDict):
    auth: AuthTypes | None
    params: QueryParamTypes | None
    headers: HeaderTypes | None
    cookies: CookieTypes | None
    verify: ssl.SSLContext | str | bool
    cert: CertTypes | None
    http1: bool
    http2: bool
    proxy: ProxyTypes | None
    mounts: typing.Mapping[str, AsyncBaseTransport | None] | None
    timeout: TimeoutTypes
    follow_redirects: bool
    limits: Limits
    max_redirects: int
    event_hooks: typing.Mapping[str, list[typing.Callable]] | None
    base_url: URLTypes
    transport: AsyncBaseTransport | None
    trust_env: bool
    default_encoding: str | typing.Callable[[bytes], str]


class ReClient:
    """Enhanced async HTTP client with retry, caching, and rate limiting.

    ReClient extends :class:`httpx.AsyncClient` with production-ready features:

    * **Automatic retries** with exponential backoff
    * **Response caching** with pluggable backends (memory, Redis)
    * **Rate limiting** to respect API quotas
    * **Middleware pipeline** for custom request/response processing
    * **Child client creation** for scoped configurations

    All :class:`httpx.AsyncClient` parameters are supported, plus additional
    Rehttpx-specific configuration options.

    Parameters
    ----------
    retry : RetryConfig, optional
        Retry configuration. Pass ``None`` to disable retries.
    cache : CacheConfig, optional
        Cache configuration. Pass ``None`` to disable caching.
    rate_limit : RateLimitConfig, optional
        Rate limiting configuration. Pass ``None`` to disable rate limiting.
    middleware : Sequence[Middleware], optional
        Additional middleware to include in the processing pipeline.
    client : httpx.AsyncClient, optional
        Pre-configured httpx client. Cannot be used with other parameters.
    parent : ReClient, optional
        Parent client for configuration inheritance (used internally).
    **kwargs
        All other parameters are passed to :class:`httpx.AsyncClient`.

    Examples
    --------
    Basic usage::

        >>> async with ReClient() as client:
        ...     response = await client.get("https://api.example.com/data")

    With caching and retries::

        >>> from rehttpx import ReClient, RetryConfig, CacheConfig
        >>> config = RetryConfig(max_attempts=3, backoff_factor=2.0)
        >>> cache = CacheConfig()  # Uses in-memory cache by default
        >>> async with ReClient(retry=config, cache=cache) as client:
        ...     response = await client.get("https://api.example.com/data")

    Child clients with scoped configuration::

        >>> base_client = ReClient(base_url="https://api.example.com")
        >>> api_v1 = base_client.with_(base_url="/v1", headers={"API-Version": "1"})
        >>> api_v2 = base_client.with_(base_url="/v2", headers={"API-Version": "2"})

    Custom middleware::

        >>> from rehttpx.middleware import Middleware
        >>>
        >>> class LoggingMiddleware(Middleware):
        ...     async def __call__(self, context, call_next):
        ...         print(f"Requesting {context.request.url}")
        ...         return await call_next(context)
        >>>
        >>> client = ReClient(middleware=[LoggingMiddleware()])

    Notes
    -----
    ReClient is fully async and should be used with ``async with`` for proper
    resource management. All HTTP methods (``get``, ``post``, etc.) are async.

    The client supports all httpx features including streaming, authentication,
    proxies, and custom transports, while adding the enhanced functionality
    described above.
    """

    id: uuid.UUID

    def __init__(
        self,
        *,
        retry: RetryConfig | UseClientDefault | None = USE_CLIENT_DEFAULT,
        cache: CacheConfig | UseClientDefault | None = USE_CLIENT_DEFAULT,
        rate_limit: RateLimitConfig | UseClientDefault | None = USE_CLIENT_DEFAULT,
        middleware: typing.Sequence[Middleware] | None = None,
        auth: AuthTypes | None = None,
        params: QueryParamTypes | None = None,
        headers: HeaderTypes | None = None,
        cookies: CookieTypes | None = None,
        verify: ssl.SSLContext | str | bool = True,
        cert: CertTypes | None = None,
        http1: bool = True,
        http2: bool = False,
        proxy: ProxyTypes | None = None,
        mounts: typing.Mapping[str, AsyncBaseTransport | None] | None = None,
        timeout: TimeoutTypes = DEFAULT_TIMEOUT_CONFIG,
        follow_redirects: bool = False,
        limits: Limits = DEFAULT_LIMITS,
        max_redirects: int = DEFAULT_MAX_REDIRECTS,
        event_hooks: typing.Mapping[str, list[typing.Callable]] | None = None,
        base_url: URLTypes = "",
        transport: AsyncBaseTransport | None = None,
        trust_env: bool = True,
        default_encoding: str | typing.Callable[[bytes], str] = "utf-8",
        client: httpx.AsyncClient | None = None,
        parent: "ReClient | None" = None,
    ) -> None:
        self.retry = retry
        self.cache = cache
        self.rate_limit = rate_limit
        self.middleware: typing.Sequence[Middleware] = (
            middleware[:] if middleware is not None else []
        )
        self.parent = parent
        if parent is not None:
            self.id = parent.id
        else:
            self.id = uuid.uuid4()

        # verify there are no cycles in the parent chain
        if parent is not None:
            cycle: ReClient | None = parent
            while cycle is not None:
                if cycle is self:
                    raise ValueError("Parent chain contains a cycle")
                cycle = cycle.parent

        # Store originally specified parameters
        self._specified_params: ClientParams = {
            "auth": auth,
            "params": params,
            "headers": headers,
            "cookies": cookies,
            "verify": verify,
            "cert": cert,
            "http1": http1,
            "http2": http2,
            "proxy": proxy,
            "mounts": mounts,
            "timeout": timeout,
            "follow_redirects": follow_redirects,
            "limits": limits,
            "max_redirects": max_redirects,
            "event_hooks": event_hooks,
            "base_url": base_url,
            "transport": transport,
            "trust_env": trust_env,
            "default_encoding": default_encoding,
        }

        if client is not None:
            passed_args = {
                "auth": auth is not None,
                "params": params is not None,
                "headers": headers is not None,
                "cookies": cookies is not None,
                "verify": verify is not True,
                "cert": cert is not None,
                "http1": http1 is not True,
                "http2": http2 is not False,
                "proxy": proxy is not None,
                "mounts": mounts is not None,
                "timeout": timeout != DEFAULT_TIMEOUT_CONFIG,
                "follow_redirects": follow_redirects is not False,
                "limits": limits != DEFAULT_LIMITS,
                "max_redirects": max_redirects != DEFAULT_MAX_REDIRECTS,
                "event_hooks": event_hooks is not None,
                "base_url": base_url != "",
                "transport": transport is not None,
                "trust_env": trust_env is not True,
                "default_encoding": default_encoding != "utf-8",
                "parent": parent is not None,
            }
            if any(passed_args.values()):
                conflicting = [arg for arg, passed in passed_args.items() if passed]
                raise ValueError(
                    f"Cannot specify `client` and other parameters: {', '.join(conflicting)}"
                )
            self._client = client
        else:
            # Merge configuration from parent if provided
            if parent is not None:
                # Merge base_url
                if base_url == "":
                    base_url = parent._specified_params["base_url"]
                elif parent._specified_params["base_url"]:
                    parent_url = URL(parent._specified_params["base_url"])
                    child_url = URL(base_url)
                    base_url = parent_url.join(child_url)

                # Merge headers
                if headers is None:
                    headers = parent._specified_params["headers"]
                else:
                    parent_headers = parent._specified_params["headers"]
                    if parent_headers is not None:
                        merged_headers = Headers(parent_headers)
                        merged_headers.update(headers)
                        headers = merged_headers

                # Merge cookies
                if cookies is None:
                    cookies = parent._specified_params["cookies"]
                else:
                    parent_cookies = parent._specified_params["cookies"]
                    if parent_cookies is not None:
                        merged_cookies = Cookies(parent_cookies)
                        merged_cookies.update(cookies)
                        cookies = merged_cookies

                # Merge params
                if params is None:
                    params = parent._specified_params["params"]
                else:
                    parent_params = parent._specified_params["params"]
                    if parent_params is not None:
                        merged_params = QueryParams(parent_params)
                        merged_params.update(params)
                        params = merged_params

                # Use parent values as defaults for other parameters
                if auth is None:
                    auth = parent._specified_params["auth"]
                if verify is True:
                    verify = parent._specified_params["verify"]
                if cert is None:
                    cert = parent._specified_params["cert"]
                if proxy is None:
                    proxy = parent._specified_params["proxy"]
                if timeout == DEFAULT_TIMEOUT_CONFIG:
                    timeout = parent._specified_params["timeout"]
                if follow_redirects is False:
                    follow_redirects = parent._specified_params["follow_redirects"]
                if limits == DEFAULT_LIMITS:
                    limits = parent._specified_params["limits"]
                if max_redirects == DEFAULT_MAX_REDIRECTS:
                    max_redirects = parent._specified_params["max_redirects"]
                if event_hooks is None:
                    event_hooks = parent._specified_params["event_hooks"]
                if trust_env is True:
                    trust_env = parent._specified_params["trust_env"]
                if default_encoding == "utf-8":
                    default_encoding = parent._specified_params["default_encoding"]

            self._client = AsyncClient(
                auth=auth,
                params=params,
                headers=headers,
                cookies=cookies,
                verify=verify,
                cert=cert,
                http1=http1,
                http2=http2,
                proxy=proxy,
                mounts=mounts,
                timeout=timeout,
                follow_redirects=follow_redirects,
                limits=limits,
                max_redirects=max_redirects,
                event_hooks=event_hooks,
                base_url=base_url,
                transport=transport,
                trust_env=trust_env,
                default_encoding=default_encoding,
            )

    def __getattribute__(self, name: str) -> typing.Any:
        """Override attribute access to handle dynamically assigned ReClient instances as descriptors."""
        # Get the attribute normally first
        attr = super().__getattribute__(name)
        if name == "parent":
            return attr

        # If it's a ReClient instance and not one of our core attributes, treat it as a descriptor
        if (
            isinstance(attr, ReClient)
            and name not in ("_specified_params", "_client")
            and not name.startswith("_")
        ):
            # Call the descriptor's __get__ method with self as the instance
            return attr.__get__(self, type(self))

        return attr

    def __set_name__(self, owner: type, name: str) -> None:
        """Called when this ReClient is assigned as a class attribute."""
        self._attr_name = name

    def __get__(self, obj: typing.Any, objtype: type | None = None) -> "ReClient":
        """Descriptor protocol: return a child client when accessed as an attribute."""
        if obj is None:
            # Accessed from class, return the descriptor itself
            return self

        # Accessed from instance, return a child client with obj as parent
        if isinstance(obj, ReClient):
            # Create a new child client with obj as parent
            # Don't pass the client parameter to ensure a new httpx.AsyncClient is created
            child_params = self._specified_params.copy()
            return ReClient(parent=obj, **child_params)
        else:
            # If accessed from a non-ReClient instance, we can't create a child
            # Return self as-is
            return self

    @property
    def specified_params(self) -> dict[str, typing.Any]:
        """Return the originally specified parameters for this client."""
        return self._specified_params.copy()  # type: ignore

    @property
    def headers(self) -> Headers:
        return self._client.headers

    @headers.setter
    def headers(self, headers: HeaderTypes) -> None:
        self._client.headers = Headers(headers)

    @property
    def cookies(self) -> Cookies:
        return self._client.cookies

    @cookies.setter
    def cookies(self, cookies: CookieTypes) -> None:
        self._client.cookies = Cookies(cookies)

    @property
    def params(self) -> QueryParamTypes:
        return self._client.params

    @params.setter
    def params(self, params: QueryParamTypes) -> None:
        self._client.params = params  # type: ignore

    @property
    def timeout(self) -> Timeout:
        return self._client.timeout

    @timeout.setter
    def timeout(self, timeout: TimeoutTypes) -> None:
        self._client.timeout = Timeout(timeout)

    @property
    def base_url(self) -> URL:
        return self._client.base_url

    @base_url.setter
    def base_url(self, url: URLTypes) -> None:
        self._client.base_url = URL(url)

    @property
    def auth(self) -> AuthTypes:
        return self._client.auth  # type: ignore

    @auth.setter
    def auth(self, auth: AuthTypes) -> None:
        self._client.auth = auth  # type: ignore

    @property
    def max_redirects(self) -> int:
        return self._client.max_redirects

    @max_redirects.setter
    def max_redirects(self, value: int) -> None:
        self._client.max_redirects = value

    @property
    def follow_redirects(self) -> bool:
        return self._client.follow_redirects

    @follow_redirects.setter
    def follow_redirects(self, value: bool) -> None:
        self._client.follow_redirects = value

    @property
    def event_hooks(
        self,
    ) -> typing.Mapping[str, list[typing.Callable[..., typing.Any]]]:
        return self._client.event_hooks

    @event_hooks.setter
    def event_hooks(
        self, hooks: typing.Mapping[str, list[typing.Callable[..., typing.Any]]]
    ) -> None:
        self._client.event_hooks = hooks  # type: ignore

    @property
    def is_closed(self) -> bool:
        return self._client.is_closed

    @property
    def trust_env(self) -> bool:
        return self._client.trust_env

    with_ = _ReClientDescriptor()

    def build_request(
        self,
        method: str,
        url: URLTypes,
        *,
        url_params: URL_PARAMS | None = None,
        content: RequestContent | None = None,
        data: RequestData | None = None,
        files: RequestFiles | None = None,
        json: typing.Any = None,
        model: typing.Type[typing.Any] | None = None,
        params: QueryParamTypes | None = None,
        headers: HeaderTypes | None = None,
        cookies: CookieTypes | None = None,
        timeout: TimeoutTypes | httpx._client.UseClientDefault = USE_CLIENT_DEFAULT,
        extensions: RequestExtensions | None = None,
    ) -> Request:
        retry = self.retry
        parent = self.parent
        while isinstance(retry, UseClientDefault) and parent is not None:
            retry = parent.retry
            parent = parent.parent
        if isinstance(retry, UseClientDefault):
            retry = RetryConfig()

        cache = self.cache
        parent = self.parent
        while isinstance(cache, UseClientDefault) and parent is not None:
            cache = parent.cache
            parent = parent.parent
        if isinstance(cache, UseClientDefault):
            cache = CacheConfig()

        rate_limit = self.rate_limit
        parent = self.parent
        while isinstance(rate_limit, UseClientDefault) and parent is not None:
            rate_limit = parent.rate_limit
            parent = parent.parent
        if isinstance(rate_limit, UseClientDefault):
            rate_limit = RateLimitConfig()

        url = self._client._merge_url(url)
        headers = self._client._merge_headers(headers)
        cookies = self._client._merge_cookies(cookies)
        params = self._client._merge_queryparams(params)
        extensions = {} if extensions is None else extensions
        if "timeout" not in extensions:
            timeout = (
                self.timeout
                if isinstance(timeout, UseClientDefault)
                else Timeout(timeout)
            )
            extensions = dict(**extensions, timeout=timeout.as_dict())
        return Request(
            method,
            url,
            retry=retry,
            cache=cache,
            rate_limit=rate_limit,
            url_params=url_params,
            content=content,
            data=data,
            files=files,
            json=json,
            model=model,
            params=params,
            headers=headers,
            cookies=cookies,
            extensions=extensions,
        )

    def build_middleware_chain(self, request: Request):
        middleware: list[Middleware] = []
        parent = self.parent
        while parent is not None:
            middleware = list(parent.middleware[:]) + list(middleware)
            parent = parent.parent
        middleware.extend(self.middleware)

        if request.cache:
            middleware.append(CacheMiddleware(request.cache))
        if request.retry:
            middleware.append(RetryMiddleware(request.retry))
        if request.rate_limit:
            middleware.append(RateLimitMiddleware(request.rate_limit))
        return MiddlewareChain(middleware)

    async def send(
        self,
        request: Request,
        *,
        stream: bool = False,
        auth: AuthTypes | httpx._client.UseClientDefault = USE_CLIENT_DEFAULT,
        follow_redirects: bool | httpx._client.UseClientDefault = USE_CLIENT_DEFAULT,
    ) -> Response:
        if stream:
            raise NotImplementedError

        ctx = RequestContext(
            client=self,
            request=request,
        )
        chain = self.build_middleware_chain(request)

        async def make_request(context: RequestContext) -> RequestContext:
            try:
                httpx_response = await self._client.send(
                    context.request,
                    stream=stream,
                    auth=auth,
                    follow_redirects=follow_redirects,
                )
                context.response = Response(httpx_response)
            except Exception as exc:
                context.error = handle_exception(context.request, exc)
                raise context.error
            return context

        await chain.initialize()
        ctx = await chain.invoke(ctx, make_request)
        await chain.shutdown()

        if not ctx.response:
            if ctx.error is None:
                ctx.error = RequestError("No response received")
            raise ctx.error
        return ctx.response

    async def request(
        self,
        method: str,
        url: URLTypes,
        *,
        url_params: URL_PARAMS | None = None,
        content: RequestContent | None = None,
        data: RequestData | None = None,
        files: RequestFiles | None = None,
        json: typing.Any = None,
        model: typing.Type[typing.Any] | None = None,
        params: QueryParamTypes | None = None,
        headers: HeaderTypes | None = None,
        cookies: CookieTypes | None = None,
        auth: AuthTypes | httpx._client.UseClientDefault = USE_CLIENT_DEFAULT,
        follow_redirects: bool | httpx._client.UseClientDefault = USE_CLIENT_DEFAULT,
        timeout: TimeoutTypes | httpx._client.UseClientDefault = USE_CLIENT_DEFAULT,
        extensions: RequestExtensions | None = None,
    ) -> Response:
        request = self.build_request(
            method=method,
            url=url,
            url_params=url_params,
            content=content,
            data=data,
            files=files,
            json=json,
            model=model,
            params=params,
            headers=headers,
            cookies=cookies,
            timeout=timeout,
            extensions=extensions,
        )
        return await self.send(request, auth=auth, follow_redirects=follow_redirects)

    @asynccontextmanager  # type: ignore
    async def stream(
        self,
        method: str,
        url: URLTypes,
        *,
        content: RequestContent | None = None,
        data: RequestData | None = None,
        files: RequestFiles | None = None,
        json: typing.Any = None,
        params: QueryParamTypes | None = None,
        headers: HeaderTypes | None = None,
        cookies: CookieTypes | None = None,
        auth: AuthTypes | httpx._client.UseClientDefault = USE_CLIENT_DEFAULT,
        follow_redirects: bool | httpx._client.UseClientDefault = USE_CLIENT_DEFAULT,
        timeout: TimeoutTypes | httpx._client.UseClientDefault = USE_CLIENT_DEFAULT,
        extensions: RequestExtensions | None = None,
    ) -> typing.AsyncGenerator[Response, None]:
        raise NotImplementedError

    async def get(
        self,
        url: URLTypes,
        *,
        url_params: URL_PARAMS | None = None,
        params: QueryParamTypes | None = None,
        headers: HeaderTypes | None = None,
        cookies: CookieTypes | None = None,
        auth: AuthTypes | httpx._client.UseClientDefault = USE_CLIENT_DEFAULT,
        follow_redirects: bool | httpx._client.UseClientDefault = USE_CLIENT_DEFAULT,
        timeout: TimeoutTypes | httpx._client.UseClientDefault = USE_CLIENT_DEFAULT,
        extensions: RequestExtensions | None = None,
    ) -> Response:
        return await self.request(
            "GET",
            url,
            url_params=url_params,
            params=params,
            headers=headers,
            cookies=cookies,
            auth=auth,
            follow_redirects=follow_redirects,
            timeout=timeout,
            extensions=extensions,
        )

    async def options(
        self,
        url: URLTypes,
        *,
        url_params: URL_PARAMS | None = None,
        params: QueryParamTypes | None = None,
        headers: HeaderTypes | None = None,
        cookies: CookieTypes | None = None,
        auth: AuthTypes | httpx._client.UseClientDefault = USE_CLIENT_DEFAULT,
        follow_redirects: bool | httpx._client.UseClientDefault = USE_CLIENT_DEFAULT,
        timeout: TimeoutTypes | httpx._client.UseClientDefault = USE_CLIENT_DEFAULT,
        extensions: RequestExtensions | None = None,
    ) -> Response:
        return await self.request(
            "OPTIONS",
            url,
            url_params=url_params,
            params=params,
            headers=headers,
            cookies=cookies,
            auth=auth,
            follow_redirects=follow_redirects,
            timeout=timeout,
            extensions=extensions,
        )

    async def head(
        self,
        url: URLTypes,
        *,
        url_params: URL_PARAMS | None = None,
        params: QueryParamTypes | None = None,
        headers: HeaderTypes | None = None,
        cookies: CookieTypes | None = None,
        auth: AuthTypes | httpx._client.UseClientDefault = USE_CLIENT_DEFAULT,
        follow_redirects: bool | httpx._client.UseClientDefault = USE_CLIENT_DEFAULT,
        timeout: TimeoutTypes | httpx._client.UseClientDefault = USE_CLIENT_DEFAULT,
        extensions: RequestExtensions | None = None,
    ) -> Response:
        return await self.request(
            "HEAD",
            url,
            url_params=url_params,
            params=params,
            headers=headers,
            cookies=cookies,
            auth=auth,
            follow_redirects=follow_redirects,
            timeout=timeout,
            extensions=extensions,
        )

    async def post(
        self,
        url: URLTypes,
        *,
        url_params: URL_PARAMS | None = None,
        content: RequestContent | None = None,
        data: RequestData | None = None,
        files: RequestFiles | None = None,
        json: typing.Any = None,
        model: typing.Type[typing.Any] | None = None,
        params: QueryParamTypes | None = None,
        headers: HeaderTypes | None = None,
        cookies: CookieTypes | None = None,
        auth: AuthTypes | httpx._client.UseClientDefault = USE_CLIENT_DEFAULT,
        follow_redirects: bool | httpx._client.UseClientDefault = USE_CLIENT_DEFAULT,
        timeout: TimeoutTypes | httpx._client.UseClientDefault = USE_CLIENT_DEFAULT,
        extensions: RequestExtensions | None = None,
    ) -> Response:
        return await self.request(
            "POST",
            url,
            url_params=url_params,
            content=content,
            data=data,
            files=files,
            json=json,
            model=model,
            params=params,
            headers=headers,
            cookies=cookies,
            auth=auth,
            follow_redirects=follow_redirects,
            timeout=timeout,
            extensions=extensions,
        )

    async def put(
        self,
        url: URLTypes,
        *,
        url_params: URL_PARAMS | None = None,
        content: RequestContent | None = None,
        data: RequestData | None = None,
        files: RequestFiles | None = None,
        json: typing.Any = None,
        model: typing.Type[typing.Any] | None = None,
        params: QueryParamTypes | None = None,
        headers: HeaderTypes | None = None,
        cookies: CookieTypes | None = None,
        auth: AuthTypes | httpx._client.UseClientDefault = USE_CLIENT_DEFAULT,
        follow_redirects: bool | httpx._client.UseClientDefault = USE_CLIENT_DEFAULT,
        timeout: TimeoutTypes | httpx._client.UseClientDefault = USE_CLIENT_DEFAULT,
        extensions: RequestExtensions | None = None,
    ) -> Response:
        return await self.request(
            "PUT",
            url,
            url_params=url_params,
            content=content,
            data=data,
            files=files,
            json=json,
            model=model,
            params=params,
            headers=headers,
            cookies=cookies,
            auth=auth,
            follow_redirects=follow_redirects,
            timeout=timeout,
            extensions=extensions,
        )

    async def patch(
        self,
        url: URLTypes,
        *,
        url_params: URL_PARAMS | None = None,
        content: RequestContent | None = None,
        data: RequestData | None = None,
        files: RequestFiles | None = None,
        json: typing.Any = None,
        model: typing.Type[typing.Any] | None = None,
        params: QueryParamTypes | None = None,
        headers: HeaderTypes | None = None,
        cookies: CookieTypes | None = None,
        auth: AuthTypes | httpx._client.UseClientDefault = USE_CLIENT_DEFAULT,
        follow_redirects: bool | httpx._client.UseClientDefault = USE_CLIENT_DEFAULT,
        timeout: TimeoutTypes | httpx._client.UseClientDefault = USE_CLIENT_DEFAULT,
        extensions: RequestExtensions | None = None,
    ) -> Response:
        return await self.request(
            "PATCH",
            url,
            url_params=url_params,
            content=content,
            data=data,
            files=files,
            json=json,
            model=model,
            params=params,
            headers=headers,
            cookies=cookies,
            auth=auth,
            follow_redirects=follow_redirects,
            timeout=timeout,
            extensions=extensions,
        )

    async def delete(
        self,
        url: URLTypes,
        *,
        url_params: URL_PARAMS | None = None,
        params: QueryParamTypes | None = None,
        headers: HeaderTypes | None = None,
        cookies: CookieTypes | None = None,
        auth: AuthTypes | httpx._client.UseClientDefault = USE_CLIENT_DEFAULT,
        follow_redirects: bool | httpx._client.UseClientDefault = USE_CLIENT_DEFAULT,
        timeout: TimeoutTypes | httpx._client.UseClientDefault = USE_CLIENT_DEFAULT,
        extensions: RequestExtensions | None = None,
    ) -> Response:
        return await self.request(
            "DELETE",
            url,
            url_params=url_params,
            params=params,
            headers=headers,
            cookies=cookies,
            auth=auth,
            follow_redirects=follow_redirects,
            timeout=timeout,
            extensions=extensions,
        )

    async def aclose(self) -> None:
        await self._client.aclose()

    async def __aenter__(self) -> "ReClient":
        await self._client.__aenter__()
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None = None,
        exc_value: BaseException | None = None,
        traceback: typing.Any | None = None,
    ) -> None:
        await self._client.__aexit__(exc_type, exc_value, traceback)
