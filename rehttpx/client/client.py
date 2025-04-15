"""
Client module providing the core Client for making HTTP requests.

This module contains the main Client class which serves as the primary interface
for making HTTP requests with rehttpx. The client manages the middleware chain, handles
request/response processing, and provides convenient methods for different HTTP verbs.

Key features:
- Asynchronous HTTP client with middleware support
- Robust error handling with configurable error responses
- Request/response lifecycle hooks via middleware
- Automatic response parsing into Pydantic models
- Comprehensive metrics collection
- Context manager support for resource management
"""

import logging
import time
import uuid
from types import TracebackType
from typing import Any, Callable, Dict, List, Optional, Type, TypeVar, Union

import httpx
from pydantic import BaseModel, HttpUrl
from urllib.parse import urljoin
from .. import logging as http_logging
from ..middleware.context import RequestContext
from ..middleware.chain import MiddlewareChain
from ..middleware.interface import Middleware, LifecycleMiddleware
from ..cache import CacheBackend
from ..config import ClientConfig, MemoryCacheOptions, RedisCacheOptions, TimeoutConfig
from ..errors import (
    HttpConnectionError,
    ErrorHandler,
    HTTPError,
    RequestTimeoutError,
    SimpleRequest,
    ValidationError,
    SimpleResponse,
)
from ..metrics import MetricsCollector, MetricsExporter
from ..cache.middleware import CacheMiddleware
from ..metrics.middleware import MetricsMiddleware
from ..circuit_breaker.middleware import CircuitBreakerMiddleware
from ..rate_limit.middleware import RateLimitMiddleware
from ..retry.middleware import RetryMiddleware
from .reuest import Request
from .response import Response
from .result import Result

logger = logging.getLogger("rehttpx")

# Type variables for middleware and models
MiddlewareT = TypeVar("MiddlewareT", bound=Middleware)  # For middleware retrieval
ResponseModelT = TypeVar(
    "ResponseModelT", bound=BaseModel
)  # For response model parsing


class Client:
    """
    The main asynchronous HTTP client class for making HTTP requests.

    Client is a flexible, middleware-based HTTP client built on top of httpx
    that provides advanced features like caching, rate limiting, circuit breaking,
    automatic retries, and metrics collection. It handles the entire request/response
    lifecycle with comprehensive error handling and response parsing capabilities.

    Features:
    - Asynchronous HTTP requests with asyncio support
    - Robust middleware pipeline for request/response processing
    - Automatic response parsing into Pydantic models
    - Configurable error handling and retries
    - Built-in caching with Redis and in-memory backends
    - Rate limiting and throttling
    - Circuit breaker pattern implementation
    - Detailed metrics collection and reporting
    - Context manager support for proper resource cleanup

    Basic usage:
    ```python
    from rehttpx import Client, ClientConfig

    async def main():
        # Create a client with default configuration
        config = ClientConfig(base_url="https://api.example.com")
        async with Client(config=config) as client:
            # Make a GET request
            result = await client.get("/users")

            # Check for successful response
            if result.error:
                print(f"Error: {result.error}")
            else:
                print(f"Status code: {result.response.status_code}")
                print(f"Response: {result.response.content}")
    ```

    The client integrates several middleware components that can be configured
    through the ClientConfig object passed during initialization.
    """

    # Public attributes
    config: ClientConfig  # Client configuration settings
    error_handler: ErrorHandler  # Error handling component
    metrics_collector: MetricsCollector  # Metrics collection component
    metrics_exporter: Optional[MetricsExporter]  # Optional metrics export component

    # Private implementation details
    _http_client: httpx.AsyncClient  # Underlying httpx client
    _middleware_chain: MiddlewareChain  # Ordered chain of middleware components
    _is_closed: bool  # Track client closure state
    _client_id: str  # Unique client identifier

    def __init__(
        self,
        config: ClientConfig,
        override_middlewares: Optional[List[Middleware]] = None,
        error_handler: Optional[ErrorHandler] = None,
        metrics_exporter: Optional[MetricsExporter] = None,
        client_id: Optional[str] = None,
        _httpx_client_instance: Optional[httpx.AsyncClient] = None,
    ):
        """
        Initializes the Client.

        Args:
            config: The client configuration object.
            override_middlewares: Optional list to replace the default middleware chain.
            error_handler: Optional custom error handler instance.
            metrics_exporter: Optional metrics exporter instance.
            client_id: Optional unique ID for this client instance (for shared state).
            _httpx_client_instance: For internal use or testing.
        """
        self.config = config
        self.error_handler = error_handler or ErrorHandler()
        self._client_id = client_id or f"client_{uuid.uuid4().hex[:8]}"

        # Set up metrics
        self.metrics_collector = MetricsCollector()
        self.metrics_exporter = metrics_exporter
        if metrics_exporter:
            logger.debug("Metrics exporter configured for HTTP client")

        # Configure default exception lists
        self._setup_default_exception_handlers()

        # Build middleware chain
        self._middleware_chain = self._build_middleware_chain(override_middlewares)

        # Initialize httpx client
        self._http_client = _httpx_client_instance or self._create_httpx_client()
        self._is_closed = False

    def _setup_default_exception_handlers(self) -> None:
        """Configure default exception lists for middleware components."""
        default_exceptions: List[Type[Exception]] = [
            RequestTimeoutError,
            HttpConnectionError,
        ]

        # Configure retry exceptions
        if self.config.retry and not self.config.retry.retry_exceptions:
            self.config.retry.retry_exceptions = default_exceptions

        # Configure circuit breaker exceptions
        if (
            self.config.circuit_breaker
            and not self.config.circuit_breaker.failure_exceptions
        ):
            self.config.circuit_breaker.failure_exceptions = default_exceptions

    def _build_middleware_chain(
        self, override_middlewares: Optional[List[Middleware]]
    ) -> MiddlewareChain:
        """
        Build the middleware chain based on configuration.

        Args:
            override_middlewares: Optional custom middleware list to use instead of config-based.

        Returns:
            Configured MiddlewareChain with appropriate middleware components.
        """
        if override_middlewares is not None:
            logger.info(
                f"Using {len(override_middlewares)} custom middleware components"
            )
            return MiddlewareChain(override_middlewares)

        # Create middleware chain using factory pattern
        middleware_factory = self._get_middleware_factory()
        middleware_list = middleware_factory.create_middleware_chain()
        middleware_chain = MiddlewareChain(middleware_list)

        logger.info(
            f"Initialized middleware chain with {len(middleware_chain)} components"
        )
        return middleware_chain

    def _get_middleware_factory(self) -> "_MiddlewareFactory":
        """
        Create a middleware factory for building the middleware chain.

        Returns:
            A middleware factory instance.
        """
        return _MiddlewareFactory(self)

    def _create_cache_backend(self) -> CacheBackend:
        """
        Create the appropriate cache backend based on configuration.

        Returns:
            Configured cache backend instance.

        Raises:
            ValueError: If cache configuration is invalid.
        """
        if self.config.cache is None or self.config.cache.backend is None:
            raise ValueError("Cache is disabled")

        cache_backend_type = self.config.cache.backend.backend_type

        if cache_backend_type == "memory" and isinstance(
            self.config.cache.backend, MemoryCacheOptions
        ):
            from ..cache.memory import MemoryCacheBackend

            return MemoryCacheBackend(self.config.cache.backend)

        elif cache_backend_type == "redis" and isinstance(
            self.config.cache.backend, RedisCacheOptions
        ):
            from ..cache.redis_cache import RedisCacheBackend

            redis_config = self.config.cache.backend
            if not redis_config:
                raise ValueError(
                    "Redis cache backend configured but no Redis config provided"
                )

            cache_backend = RedisCacheBackend(redis_config)
            host = redis_config.host
            port = redis_config.port
            logger.info(f"Using Redis cache backend at {host}:{port}")
            return cache_backend

        raise ValueError(f"Unsupported cache backend type: {cache_backend_type}")

    def _create_httpx_client(self) -> httpx.AsyncClient:
        """
        Create and configure the internal httpx client.

        This method sets up the httpx.AsyncClient with connection pooling, timeouts,
        authentication, and other settings from the configuration.

        Returns:
            Configured httpx.AsyncClient instance with properly configured connection settings.
        """
        timeout = self._configure_timeout()
        headers = self.config.default_headers or {}

        # Configure connection pooling limits
        conn_config = self.config.connection
        limits = httpx.Limits(
            max_connections=conn_config.max_connections,
            max_keepalive_connections=conn_config.max_keepalive_connections,
            keepalive_expiry=conn_config.keepalive_expiry,
        )

        # Log connection pooling settings
        logger.debug(
            f"Configuring connection pool: max={conn_config.max_connections}, "
            f"keepalive={conn_config.max_keepalive_connections}, "
            f"expiry={conn_config.keepalive_expiry}s"
        )

        # Configure HTTP/2 support if enabled
        http2 = conn_config.http2
        if http2:
            logger.debug("HTTP/2 support enabled")

        # Configure transport parameters
        transport_kwargs: Dict[str, Any] = {}

        # Configure per-host connection limits if specified
        if conn_config.max_connections_per_host is not None:
            # HTTP/1.1 transport
            transport_kwargs["http1"] = {
                "max_keepalive_connections_per_host": (
                    conn_config.http1_max_connections_per_host
                    or conn_config.max_connections_per_host
                )
            }

            # HTTP/2 transport (if enabled)
            if http2:
                transport_kwargs["http2"] = {
                    "max_streams_per_connection": (
                        conn_config.http2_max_connections_per_host
                        or conn_config.max_connections_per_host
                    )
                }

            logger.debug(
                f"Configured per-host connection limits: "
                f"HTTP/1.1={transport_kwargs.get('http1', {}).get('max_keepalive_connections_per_host')}, "
                f"HTTP/2={transport_kwargs.get('http2', {}).get('max_streams_per_connection')}"
            )

        # Configure local network binding if specified
        if conn_config.local_address:
            transport_kwargs["local_address"] = conn_config.local_address
            logger.debug(f"Using local network address: {conn_config.local_address}")

        # Configure Unix Domain Socket if specified
        if conn_config.uds:
            transport_kwargs["uds"] = conn_config.uds
            logger.debug(f"Using Unix Domain Socket: {conn_config.uds}")

        # Configure network interface if specified
        if conn_config.network_interface:
            transport_kwargs["network_interface"] = conn_config.network_interface
            logger.debug(f"Using network interface: {conn_config.network_interface}")

        # Configure connection retry settings
        if conn_config.retries > 0:
            transport_kwargs["retries"] = conn_config.retries
            logger.debug(f"Connection establishment retries: {conn_config.retries}")

        # Configure proxy settings if provided
        if self.config.proxy:
            proxy_config = self.config.proxy

            # Configure proxies through the transport
            if proxy_config.url:
                proxy_url = str(proxy_config.url)
                logger.debug(f"Using proxy server: {proxy_url}")

                proxy_headers = proxy_config.headers or {}

                # Create proxy instance with headers if needed
                if proxy_headers:
                    logger.debug("Adding custom headers to proxy")
                    transport_kwargs["proxy"] = httpx.Proxy(
                        url=proxy_url, headers=proxy_headers
                    )
                else:
                    transport_kwargs["proxy"] = proxy_url

            # Configure no_proxy entries
            if proxy_config.no_proxy:
                no_proxy_list = proxy_config.no_proxy
                transport_kwargs["no_proxy"] = no_proxy_list
                logger.debug(f"Configured no_proxy entries: {', '.join(no_proxy_list)}")

            # Trust environment variables if specified
            transport_kwargs["trust_env"] = proxy_config.trust_env

            if proxy_config.trust_env and not proxy_config.url:
                logger.debug("Using environment variables for proxy configuration")

        # Configure TLS/SSL settings if provided
        if self.config.tls:
            tls_config = self.config.tls

            # Configure verification
            verify = tls_config.verify
            if verify is False:
                logger.warning(
                    "SSL certificate verification is disabled. "
                    "This is insecure and should not be used in production."
                )

            # Configure SSL context if provided
            if tls_config.ssl_context:
                transport_kwargs["ssl_context"] = tls_config.ssl_context
                logger.debug("Using custom SSL context")

            # Configure client certificate
            if tls_config.cert:
                cert = tls_config.cert
                if isinstance(cert, tuple):
                    logger.debug("Using client certificate with separate key file")
                else:
                    logger.debug("Using client certificate for mutual TLS")

            # Configure HTTP/2 upgrade if specified
            if tls_config.http2_upgrade is not None:
                # Override the connection config http2 setting
                http2 = tls_config.http2_upgrade
                logger.debug(f"HTTP/2 upgrade over TLS: {http2}")

            # Configure trust_env for SSL
            if "trust_env" not in transport_kwargs:
                transport_kwargs["trust_env"] = tls_config.trust_env

            # Add any additional CA certificates
            if tls_config.ca_certs:
                for ca_cert in tls_config.ca_certs:
                    logger.debug(f"Using additional CA certificate: {ca_cert}")

        # Add TLS verification settings to main client args if specified
        client_kwargs: Dict[str, Any] = {
            "base_url": str(self.config.base_url),
            "timeout": timeout,
            "headers": headers,
            "auth": self.config.auth,
            "follow_redirects": self.config.follow_redirects,
            "limits": limits,
            "http2": http2,
        }

        # Add verification and cert settings from TLS config if present
        if self.config.tls:
            client_kwargs["verify"] = self.config.tls.verify

            if self.config.tls.cert:
                client_kwargs["cert"] = self.config.tls.cert

        # Add transport with all other transport-specific settings
        if transport_kwargs:
            client_kwargs["transport"] = httpx.AsyncHTTPTransport(**transport_kwargs)

        # Create and return the configured client with all settings
        return httpx.AsyncClient(**client_kwargs)

    def _configure_timeout(self) -> httpx.Timeout:
        """
        Configure httpx timeout settings based on configuration.

        The method handles both simple float timeouts and the enhanced TimeoutConfig
        with granular control over different aspects of the request lifecycle.

        Returns:
            Configured httpx.Timeout object.
        """
        if isinstance(self.config.timeout, float):
            return httpx.Timeout(self.config.timeout)

        # Use TimeoutConfig with enhanced options
        timeout_config = self.config.timeout

        # HTTPX expects these parameters in a specific way
        if timeout_config.total is not None:
            # If total is specified, create a timeout with total value
            return httpx.Timeout(timeout_config.total)
        else:
            # Otherwise, create a timeout with individual values
            return httpx.Timeout(
                connect=timeout_config.connect,
                read=timeout_config.read,
                write=timeout_config.write,
                pool=timeout_config.pool,
            )

    def _get_request_timeout(
        self, kwargs: Dict[str, Any], context: Optional[RequestContext] = None
    ) -> Optional[httpx.Timeout]:
        """
        Get the timeout configuration for a specific request.

        This method handles per-request timeout overrides, applying them on top of
        the client's default timeout configuration. It prioritizes:
        1. Explicit timeout in the function kwargs
        2. Timeout stored in the request context config
           (e.g., set by retry middleware during retries)
        3. Default client timeout

        Args:
            kwargs: The keyword arguments passed to the request method.
            context: Optional request context which may contain timeout configuration.

        Returns:
            Configured httpx.Timeout object or None if no override is specified.
        """
        # First check if timeout is provided in the request kwargs
        request_timeout = kwargs.pop("timeout", None)

        # If not in kwargs, check if it's in the request context config
        if request_timeout is None and context is not None:
            request_context_timeout = context.request.config.get("timeout")
            if request_context_timeout is not None:
                logger.debug(
                    f"Using timeout from request context: {request_context_timeout}"
                )
                request_timeout = request_context_timeout

        # If no timeout specified, use default client timeout
        if request_timeout is None:
            return None

        # Simple float timeout
        if isinstance(request_timeout, (int, float)):
            return httpx.Timeout(request_timeout)

        # Handle TimeoutConfig instance
        if isinstance(request_timeout, TimeoutConfig):
            # HTTPX expects these parameters in a specific way
            if request_timeout.total is not None:
                # If total is specified, create a timeout with total value
                return httpx.Timeout(request_timeout.total)
            else:
                # Otherwise, create a timeout with individual values
                return httpx.Timeout(
                    connect=request_timeout.connect,
                    read=request_timeout.read,
                    write=request_timeout.write,
                    pool=request_timeout.pool,
                )

        # Pass through if it's already an httpx.Timeout object
        if isinstance(request_timeout, httpx.Timeout):
            return request_timeout

        # For any other type, log a warning and use client default
        logger.warning(
            f"Ignoring invalid timeout type: {type(request_timeout)}. "
            f"Expected float, TimeoutConfig, or httpx.Timeout."
        )
        return None

    async def request(
        self,
        method: str,
        url: str,
        *,
        response_model: Optional[Type[ResponseModelT]] = None,
        raise_for_status: Optional[bool] = None,
        timeout: Optional[Union[float, TimeoutConfig, httpx.Timeout]] = None,
        **kwargs: Any,
    ) -> Result[ResponseModelT]:
        """
        Core method for making HTTP requests with middleware processing and error handling.

        This is the primary method used by all convenience methods (get, post, etc.) to execute
        HTTP requests. It manages the full request lifecycle including middleware processing,
        sending the HTTP request, handling responses, and error management.

        Features:
        - Full middleware pipeline processing
        - Automatic response parsing into Pydantic models
        - Comprehensive error handling
        - Metrics collection
        - Support for all HTTPX parameters

        Args:
            method: HTTP method (e.g., "GET", "POST", "PUT").
            url: Request URL (absolute or relative to base_url).
            response_model: Optional Pydantic model to parse the response into.
            raise_for_status: Optional override for the config's raise_for_status setting.
            timeout: Optional per-request timeout override (as float seconds or TimeoutConfig).
            **kwargs: Additional arguments passed to HTTPX, including:
                - headers: Dict of HTTP headers to send
                - params: Dict or list of tuples for query parameters
                - json: Data to send as JSON in the request body
                - data: Form data to send in the request
                - files: Files to send in the request
                - cookies: Dict of cookies to send
                - auth: Authentication tuple or object

        Returns:
            A Result object containing:
                - response: The HTTP response (if successful)
                - data: The parsed response data (if response_model was provided)
                - error: Any error that occurred (if unsuccessful)
                - metrics: Timing and performance metrics for the request

        Raises:
            HTTPError: If an unhandled error occurs and raise_for_status is True.
            ValidationError: If response model validation fails and raise_for_status is True.
            RequestTimeoutError: If the request times out based on specified timeout settings.
        """
        # Setup the request context and handle the timeout
        if timeout is not None:
            kwargs["timeout"] = timeout
        context = self._prepare_request_context(method, url, raise_for_status, kwargs)

        # Execute the request through the middleware chain and process any responses
        result = await self._execute_request_pipeline(context, kwargs, response_model)

        return result

    async def _execute_request_pipeline(
        self,
        context: RequestContext,
        kwargs: Dict[str, Any],
        response_model: Optional[Type[BaseModel]] = None,
    ) -> Result:
        """
        Execute the complete request pipeline, from middleware processing to response parsing.

        This method handles:
        1. Processing the request through middleware chain
        2. Making the actual HTTP request if no middleware short-circuits
        3. Handling errors according to configuration
        4. Parsing responses into models if requested
        5. Recording metrics

        Args:
            context: The prepared request context
            kwargs: Additional arguments for the request
            response_model: Optional model to parse the response into

        Returns:
            A Result object with response, data, error, and metrics

        Raises:
            HTTPError: If an error occurs and raise_for_status is True
            ValidationError: If response validation fails and raise_for_status is True
        """
        # Log pipeline start with request details
        logger.debug(
            f"[{context.request_id}] Starting request pipeline: {context.request.method} {context.request.url_str}"
        )

        # Log request body if present and debug logging enabled
        if logger.isEnabledFor(logging.DEBUG):
            body = kwargs.get("json") or kwargs.get("data")
            if body:
                body_type = "JSON" if "json" in kwargs else "form data"
                body_preview = str(body)
                if len(body_preview) > 200:
                    body_preview = body_preview[:200] + "..."
                logger.debug(
                    f"[{context.request_id}] Request {body_type}: {body_preview}"
                )

        # Create a final handler function that will make the actual HTTP request
        async def make_http_request(ctx: RequestContext) -> RequestContext:
            await self._make_http_request(ctx, kwargs)
            return ctx

        # Process the middleware chain
        pipeline_start_time = time.monotonic()
        try:
            context = await self._middleware_chain.invoke(context)
            
            # If no response in context after middleware, make the HTTP request
            if context.response is None and context.error is None:
                await make_http_request(context)
        except Exception as e:
            # If an error wasn't already set in the context, set it now
            if context.error is None:
                context.error = e
                
            # Not re-raising here as we'll handle the error in the result creation

        # Create the result object
        result = self._create_result(context)

        # Handle errors based on configuration
        final_raise_for_status = context.request.config.get(
            "raise_for_status", self.config.raise_for_status
        )
        if result.error:
            logger.debug(
                f"[{context.request_id}] Error occurred: {type(result.error).__name__}, raise_for_status={final_raise_for_status}"
            )
            if final_raise_for_status:
                logger.debug(
                    f"[{context.request_id}] Raising error to caller (raise_for_status=True)"
                )
                raise result.error

        # Parse response into model if needed
        if response_model and result.response and not result.error:
            logger.debug(
                f"[{context.request_id}] Parsing response into {response_model.__name__} model"
            )
            self._parse_response_model(result, response_model, context)

        # Record metrics
        await self._record_request_metrics(result, context)

        # Log pipeline completion with timing
        pipeline_duration = (time.monotonic() - pipeline_start_time) * 1000
        logger.debug(
            f"[{context.request_id}] Request pipeline completed in {pipeline_duration:.2f}ms: "
            f"{context.request.method} {context.request.url_str} "
            f"{'→ ' + str(result.response.status_code) if result.response else '(no response)'}"
        )

        return result

    def _prepare_request_context(
        self,
        method: str,
        url: str,
        raise_for_status: Optional[bool],
        kwargs: Dict[str, Any],
    ) -> RequestContext:
        """
        Prepare the request context for processing.

        Args:
            method: HTTP method to use.
            url: URL to request.
            raise_for_status: Whether to raise exceptions for HTTP errors.
            kwargs: Additional request parameters.

        Returns:
            Initialized RequestContext.
        """
        # Resolve the full URL
        full_url_str = self._resolve_url(url)
        logger.debug(f"Resolved URL: {url} → {full_url_str}")

        # Create Request object
        request = Request(
            method=method,
            url=HttpUrl(full_url_str),
            headers=kwargs.get("headers", {}),
            params=kwargs.get("params"),
            content=None,  # Will be set by httpx
        )

        # Log headers with sensitive data masked
        if logger.isEnabledFor(logging.DEBUG) and kwargs.get("headers"):
            from ..logging import _mask_sensitive_values, DEFAULT_SENSITIVE_HEADERS

            masked_headers = _mask_sensitive_values(
                kwargs.get("headers", {}), DEFAULT_SENSITIVE_HEADERS
            )
            logger.debug(f"Request headers: {masked_headers}")

        # Create RequestContext
        context = RequestContext(
            request=request,
            config=self.config,
        )

        # Store raise_for_status setting
        final_raise_for_status = (
            raise_for_status
            if raise_for_status is not None
            else self.config.raise_for_status
        )
        context.request.config["raise_for_status"] = final_raise_for_status

        # Store any per-request timeout value
        if "timeout" in kwargs:
            timeout_value = kwargs["timeout"]
            context.request.config["timeout"] = timeout_value
            logger.debug(
                f"[{context.request_id}] Using custom timeout: {timeout_value}"
            )

        # Log context creation
        logger.debug(
            f"[{context.request_id}] Created request context: {method} {full_url_str} "
            f"(raise_for_status={final_raise_for_status})"
        )

        return context

    def _resolve_url(self, url: str) -> str:
        """
        Resolve a URL against the base URL if it's relative.

        Args:
            url: URL string to resolve.

        Returns:
            Fully resolved URL string.
        """
        if isinstance(url, str) and not url.startswith(("http://", "https://")):
            # It's a relative path, join with base_url
            return urljoin(str(self.config.base_url), url.lstrip("/"))

        # It's already an absolute URL
        return str(url)

    async def _make_http_request(
        self, context: RequestContext, kwargs: Dict[str, Any]
    ) -> None:
        """
        Execute the HTTP request and process the response.

        Args:
            context: The request context.
            kwargs: Additional arguments to pass to httpx.
        """
        # Log request start with detailed information
        request_method = context.request.method
        request_url = context.request.url_str
        logger.debug(
            f"[{context.request_id}] Making HTTP request: {request_method} {request_url}"
        )

        # Record request timing
        request_start_time = time.monotonic()

        try:
            # Configure the timeout for this specific request
            request_timeout = self._get_request_timeout(kwargs, context)
            if request_timeout is not None:
                timeout_info = (
                    f"{request_timeout}"
                    if isinstance(request_timeout, (int, float))
                    else (
                        f"connect={request_timeout.connect}s, "
                        f"read={request_timeout.read}s, "
                        f"write={request_timeout.write}s, "
                        f"pool={request_timeout.pool}s"
                    )
                )
                kwargs["timeout"] = request_timeout
                logger.debug(f"[{context.request_id}] Using timeout: {timeout_info}")

            # Log request details in debug mode
            if logger.isEnabledFor(logging.DEBUG):
                log_params = {}

                # Add important request details to log
                if context.request.params:
                    param_preview = str(context.request.params)
                    if len(param_preview) > 100:
                        param_preview = param_preview[:100] + "..."
                    log_params["params"] = param_preview

                # Check for auth
                if kwargs.get("auth") or "Authorization" in context.request.headers:
                    log_params["auth"] = "***MASKED***"

                # Check for content length
                if kwargs.get("content") or kwargs.get("json") or kwargs.get("data"):
                    content_type = "unknown"
                    if kwargs.get("json"):
                        content_type = "json"
                    elif kwargs.get("data"):
                        content_type = "form"
                    elif kwargs.get("content"):
                        content_type = "raw"
                    log_params["content_type"] = content_type

                if log_params:
                    logger.debug(
                        f"[{context.request_id}] Request details: {log_params}"
                    )

            # Execute the actual request
            logger.debug(f"[{context.request_id}] Sending request to server...")
            httpx_response = await self._http_client.request(
                context.request.method,
                context.request.url_str,
                headers=context.request.headers,
                params=context.request.params,
                follow_redirects=self.config.follow_redirects,
                **kwargs,
            )

            # Calculate request duration
            request_duration = (time.monotonic() - request_start_time) * 1000
            logger.debug(
                f"[{context.request_id}] Received response in {request_duration:.2f}ms: "
                f"{httpx_response.status_code} {request_method} {request_url}"
            )

            # Convert httpx response to our Response model
            logger.debug(
                f"[{context.request_id}] Converting response to internal format..."
            )
            context.response = self._create_response_from_httpx(httpx_response, context)

            # Read the response content
            await httpx_response.aread()

            # Log response characteristics
            content_length = (
                len(context.response.content) if context.response.content else 0
            )
            content_type = context.response.headers.get("content-type", "unknown")
            logger.debug(
                f"[{context.request_id}] Response details: "
                f"size={content_length} bytes, type={content_type}"
            )

            # Log response and check for errors
            http_logging.log_http_response(context, context.response)

            # Check for error status codes
            if not context.response.is_success:
                logger.debug(
                    f"[{context.request_id}] Response indicates error status: {context.response.status_code}"
                )

            # Handle response error statuses
            self.error_handler.handle_response(context.response)

            # Log successful response handling
            logger.debug(
                f"[{context.request_id}] Response processing complete: {context.response.status_code}"
            )

        except HTTPError as e:
            # Log error handling for our own exception types
            logger.debug(
                f"[{context.request_id}] Handling rehttpx HTTPError: {type(e).__name__}: {str(e)}"
            )
            self._handle_request_error(context, e, type(e).__name__)

        except httpx.HTTPError as e:
            # Log error handling for HTTPX library errors
            logger.debug(
                f"[{context.request_id}] Handling httpx error: {type(e).__name__}: {str(e)}"
            )
            context.error = self.error_handler.handle_exception(context.request, e)
            http_logging.log_http_error(context, context.error, type(e).__name__)

        except Exception as e:
            # Log unexpected errors
            logger.debug(
                f"[{context.request_id}] Unexpected error during request: {type(e).__name__}: {str(e)}"
            )
            self._handle_unexpected_error(context, e)

        finally:
            # Log request completion with timing
            request_total_duration = (time.monotonic() - request_start_time) * 1000
            logger.debug(
                f"[{context.request_id}] HTTP request processing completed in {request_total_duration:.2f}ms: "
                f"{request_method} {request_url}"
            )

    def _create_response_from_httpx(
        self, httpx_response: httpx.Response, context: RequestContext
    ) -> Response:
        """
        Convert an httpx Response to our Response model.

        Args:
            httpx_response: The httpx response object.
            context: The request context.

        Returns:
            Our Response model.
        """
        return Response(
            status_code=httpx_response.status_code,
            headers=dict(httpx_response.headers),
            content=httpx_response.content,
            encoding=httpx_response.encoding,
            http_version=httpx_response.http_version,
            request=context.request,
            history=self._convert_httpx_history(httpx_response.history),
        )

    def _handle_request_error(
        self, context: RequestContext, error: HTTPError, error_type: str
    ) -> None:
        """
        Handle errors that occur during the request.

        Args:
            context: The request context.
            error: The error that occurred.
            error_type: The type of error.
        """
        context.error = error
        http_logging.log_http_error(context, error, error_type)

    def _handle_unexpected_error(
        self, context: RequestContext, error: Exception
    ) -> None:
        """
        Handle unexpected errors during request execution.

        Args:
            context: The request context.
            error: The unexpected error.
        """
        simple_request = SimpleRequest(
            method=context.request.method, url=context.request.url
        )
        context.error = HTTPError(
            message=f"Unexpected error during request execution: {error}",
            request=simple_request,
            original_error=error,
        )
        http_logging.log_http_error(context, context.error, "UnexpectedRequestError")

    def _convert_httpx_history(
        self, httpx_history: List[httpx.Response]
    ) -> List[Response]:
        """
        Convert httpx response history to our Response objects.

        Args:
            httpx_history: List of httpx Response objects.

        Returns:
            List of our Response objects.
        """
        history = []
        for resp in httpx_history:
            # Create a Request reflecting the request for that specific redirect step
            redirect_request = Request(
                method=resp.request.method,
                url=HttpUrl(str(resp.request.url)),
                headers=dict(resp.request.headers),
                params=dict(resp.request.url.params),
            )
            history.append(
                Response(
                    status_code=resp.status_code,
                    headers=dict(resp.headers),
                    content=resp.content,
                    encoding=resp.encoding,
                    http_version=resp.http_version,
                    request=redirect_request,
                    history=[],  # No nested history for historical items
                )
            )
        return history

    def _parse_response_model(
        self, result: Result, response_model: Type[BaseModel], context: RequestContext
    ) -> None:
        """
        Parse the response into the provided model.

        Args:
            result: The result object to update.
            response_model: The model to parse into.
            context: The request context.
        """
        # Log the start of model parsing
        model_name = response_model.__name__
        logger.debug(f"[{context.request_id}] Parsing response into {model_name} model")

        # Get content info for logging
        content_length = (
            len(result.response.content)
            if result.response and result.response.content
            else 0
        )

        # Log content preview in debug mode
        if logger.isEnabledFor(logging.DEBUG) and content_length > 0:
            try:
                # Try to decode as text for logging
                preview_length = min(content_length, 200)
                content = (
                    result.response.content
                    if result.response and result.response.content
                    else ""
                )
                if isinstance(content, bytes):
                    content = content.decode(
                        (result.response and result.response.encoding) or "utf-8"
                    )
                content_preview = content[:preview_length]
                if content_length > preview_length:
                    content_preview += "..."
                logger.debug(
                    f"[{context.request_id}] Response content preview ({content_length} bytes): {content_preview}"
                )
            except Exception:
                # Log binary content length
                logger.debug(
                    f"[{context.request_id}] Binary response content ({content_length} bytes)"
                )

        # Start validation timer
        validation_start = time.monotonic()

        try:
            # Attempt to parse the response into the model
            result.data = response_model.model_validate_json(
                result.response.content if result.response else b""
            )

            # Calculate and log validation duration
            validation_duration = (time.monotonic() - validation_start) * 1000
            logger.debug(
                f"[{context.request_id}] Successfully parsed response into {model_name} "
                f"in {validation_duration:.2f}ms"
            )

        except Exception as e:
            # Calculate and log validation error duration
            validation_duration = (time.monotonic() - validation_start) * 1000
            logger.debug(
                f"[{context.request_id}] Failed to parse response into {model_name} "
                f"after {validation_duration:.2f}ms: {type(e).__name__}: {str(e)}"
            )

            # Create detailed validation error
            validation_error = self._create_validation_error(context, response_model, e)
            result.error = validation_error

            # Log the detailed validation error with its context
            error_type = type(validation_error).__name__
            model_type = response_model.__name__
            status_code = result.response.status_code if result.response else "N/A"

            logger.debug(
                f"[{context.request_id}] Validation error details: type={error_type}, "
                f"model={model_type}, status={status_code}"
            )

            # Log the full error through the logging module
            http_logging.log_request_error(
                context.request_id,
                context.request.url_str,
                "ValidationError",
                str(validation_error),  # Use the enhanced error message
            )

            # Check if we should raise the validation error
            raise_for_status = context.request.config.get(
                "raise_for_status", self.config.raise_for_status
            )
            if raise_for_status:
                logger.debug(
                    f"[{context.request_id}] Raising validation error (raise_for_status=True)"
                )
                raise validation_error
            else:
                logger.debug(
                    f"[{context.request_id}] Storing validation error on result object (raise_for_status=False)"
                )

    def _create_validation_error(
        self,
        context: RequestContext,
        response_model: Type[BaseModel],
        original_error: Exception,
    ) -> ValidationError:
        """
        Create a ValidationError for response parsing failures.

        This method creates a detailed ValidationError with:
        - A specific message about what failed in the validation
        - Information about the response that failed validation
        - Structured details that extract validation errors from Pydantic
        - Preview of the response content for debugging

        Args:
            context: The request context.
            response_model: The model that failed validation.
            original_error: The original exception.

        Returns:
            ValidationError instance with enhanced details.
        """
        simple_request = SimpleRequest(
            method=context.request.method, url=context.request.url
        )
        simple_response = None

        if context.response:
            simple_response = SimpleResponse(
                status_code=context.response.status_code,
                content=context.response.content,
            )

        # Create a detailed error message that includes specifics about the validation failure
        base_message = f"Failed to parse response into {response_model.__name__}"

        # Extract validation details for the error message and details dictionary
        validation_details: Dict[str, Any] = {}
        content_preview = ""

        # Add response content preview if available
        if context.response and context.response.content:
            # Get a content preview for context (safely handle binary data)
            try:
                # Try to decode as UTF-8 and limit to a reasonable preview length
                preview_length = 200
                content_str = context.response.content.decode("utf-8")
                if len(content_str) > preview_length:
                    content_preview = content_str[:preview_length] + "..."
                else:
                    content_preview = content_str
                validation_details["content_preview"] = content_preview
            except UnicodeDecodeError:
                # If it's binary data we can't decode, just indicate that
                content_preview = (
                    f"[Binary data, {len(context.response.content)} bytes]"
                )
                validation_details["content_type"] = "binary"
                validation_details["content_length"] = len(context.response.content)

        # Try to extract structured validation errors from Pydantic
        # Pydantic v2 uses ValidationError from pydantic.errors, which has errors list
        if hasattr(original_error, "errors") and isinstance(
            original_error.errors, list
        ):
            # Extract error details from Pydantic ValidationError
            validation_details["validation_errors"] = []
            for err in original_error.errors():  # type: ignore
                location = ".".join(str(loc) for loc in err.get("loc", []))
                validation_details["validation_errors"].append(
                    {
                        "location": location,
                        "type": err.get("type", "unknown"),
                        "message": err.get("msg", "unknown error"),
                    }
                )

            # Add detailed error locations to the message
            if validation_details["validation_errors"]:
                error_details = "; ".join(
                    f"{err['location']}: {err['message']}"
                    for err in validation_details["validation_errors"]
                )
                base_message = f"{base_message}: {error_details}"
        else:
            # For non-Pydantic validation errors or older versions, use the original error message
            error_type = type(original_error).__name__
            error_msg = str(original_error)
            validation_details["error_type"] = error_type
            validation_details["error_message"] = error_msg

            # Add the error type and message to the base message
            if error_msg:
                base_message = f"{base_message}: {error_type}: {error_msg}"

        # Create the validation error with detailed info
        return ValidationError(
            message=base_message,
            request=simple_request,
            response=simple_response,
            original_error=original_error,
            details=validation_details,
        )

    async def _record_request_metrics(
        self, result: Result, context: RequestContext
    ) -> None:
        """
        Log metrics for the completed request.

        This method only logs the request completion details for observability.
        The actual metric recording is handled by the MetricsMiddleware to avoid
        potential deadlocks with multiple lock acquisitions.

        Args:
            result: The result object.
            context: The request context.
        """
        if not result.response:
            return

        status_code = result.response.status_code
        duration_ms = context.metrics.total_duration_ms or 0

        # Log request completion
        redirect_info = ""
        if context.metrics.redirect_count > 0:
            redirect_info = f" [Redirects: {context.metrics.redirect_count}]"

        # Only log the completion, don't interact with metrics collector here
        # to avoid potential deadlocks with MetricsMiddleware
        http_logging.log_request_complete(
            context.request_id,
            context.request.method,
            str(context.request.url),
            status_code,
            duration_ms,
            redirects=redirect_info,
        )

    def _create_result(self, context: RequestContext) -> Result:
        """
        Create a Result object from the RequestContext.

        Args:
            context: The request context.

        Returns:
            Result object.
        """
        # Calculate total duration if not already set
        if context.metrics.total_duration_ms is None:
            end_time = time.monotonic()
            context.metrics.total_duration_ms = (end_time - context.start_time) * 1000

        return Result(
            request=context.request,
            response=context.response,
            error=context.error,
            metrics=context.metrics,
        )

    # --- Convenience HTTP Methods ---

    async def get(
        self,
        url: str,
        *,
        response_model: Optional[Type[ResponseModelT]] = None,
        timeout: Optional[Union[float, TimeoutConfig, httpx.Timeout]] = None,
        **kwargs: Any,
    ) -> Result[ResponseModelT]:
        """
        Send a GET request to retrieve resources from the specified URL.

        This is a convenience method that calls the underlying `request()` method with the
        HTTP method set to "GET". GET requests are used to retrieve data from a server
        without modifying any resources.

        Args:
            url: The URL to request (absolute or relative to base_url).
            response_model: Optional Pydantic model to parse the response into.
            timeout: Optional per-request timeout override (as float seconds or TimeoutConfig).
            **kwargs: Additional arguments to pass to the request method, such as:
                - headers: Dict of HTTP headers to send
                - params: Dict or list of tuples for query parameters
                - cookies: Dict of cookies to send
                - auth: Authentication tuple or object

        Returns:
            Result object containing:
                - response: The HTTP response
                - data: The parsed response data (if response_model was provided)
                - error: Any error that occurred
                - metrics: Performance metrics for the request
        """
        return await self.request(
            "GET", url, response_model=response_model, timeout=timeout, **kwargs
        )

    async def _serialize_model_data(
        self,
        method: str,
        url: str,
        json: Optional[Union[Dict[str, Any], BaseModel]] = None,
        data: Optional[Any] = None,
        response_model: Optional[Type[ResponseModelT]] = None,
        timeout: Optional[Union[float, TimeoutConfig, httpx.Timeout]] = None,
        **kwargs: Any,
    ) -> Result[ResponseModelT]:
        """
        Helper method for HTTP methods that can send JSON/data payloads.

        Args:
            method: HTTP method to use.
            url: The URL to request.
            json: Optional JSON data to send.
            data: Optional form data to send.
            response_model: Optional model to parse the response into.
            timeout: Optional per-request timeout override (as float seconds or TimeoutConfig).
            **kwargs: Additional arguments to pass to the request method.

        Returns:
            Result object.
        """
        # Handle Pydantic model serialization
        if isinstance(json, BaseModel):
            json = json.model_dump(exclude_unset=True)

        return await self.request(
            method,
            url,
            json=json,
            data=data,
            response_model=response_model,
            timeout=timeout,
            **kwargs,
        )

    async def post(
        self,
        url: str,
        *,
        json: Optional[Union[Dict[str, Any], BaseModel]] = None,
        data: Optional[Any] = None,
        response_model: Optional[Type[ResponseModelT]] = None,
        timeout: Optional[Union[float, TimeoutConfig, httpx.Timeout]] = None,
        **kwargs: Any,
    ) -> Result[ResponseModelT]:
        """
        Send a POST request to create a new resource or submit data.

        This method is used to create new resources, submit form data, or perform other
        operations that change the server state. It automatically handles serialization
        of Pydantic models to JSON when passed as the `json` parameter.

        Args:
            url: The URL to request (absolute or relative to base_url).
            json: Optional JSON data to send in the request body. Can be a dict or a Pydantic model.
            data: Optional form data to send in the request body.
            response_model: Optional Pydantic model to parse the response into.
            timeout: Optional per-request timeout override (as float seconds or TimeoutConfig).
            **kwargs: Additional arguments to pass to the request method.

        Returns:
            Result object containing the response, parsed data, error, and metrics.
        """
        return await self._serialize_model_data(
            "POST",
            url,
            json=json,
            data=data,
            response_model=response_model,
            timeout=timeout,
            **kwargs,
        )

    async def put(
        self,
        url: str,
        *,
        json: Optional[Union[Dict[str, Any], BaseModel]] = None,
        data: Optional[Any] = None,
        response_model: Optional[Type[ResponseModelT]] = None,
        timeout: Optional[Union[float, TimeoutConfig, httpx.Timeout]] = None,
        **kwargs: Any,
    ) -> Result[ResponseModelT]:
        """
        Send a PUT request to replace or update an existing resource.

        PUT is used to completely replace an existing resource with the provided data.
        Unlike PATCH which performs partial updates, PUT typically requires sending
        the complete representation of the resource.

        Args:
            url: The URL to request (absolute or relative to base_url).
            json: Optional JSON data to send in the request body. Can be a dict or a Pydantic model.
            data: Optional form data to send in the request body.
            response_model: Optional Pydantic model to parse the response into.
            timeout: Optional per-request timeout override (as float seconds or TimeoutConfig).
            **kwargs: Additional arguments to pass to the request method.

        Returns:
            Result object containing the response, parsed data, error, and metrics.
        """
        return await self._serialize_model_data(
            "PUT",
            url,
            json=json,
            data=data,
            response_model=response_model,
            timeout=timeout,
            **kwargs,
        )

    async def patch(
        self,
        url: str,
        *,
        json: Optional[Union[Dict[str, Any], BaseModel]] = None,
        data: Optional[Any] = None,
        response_model: Optional[Type[ResponseModelT]] = None,
        timeout: Optional[Union[float, TimeoutConfig, httpx.Timeout]] = None,
        **kwargs: Any,
    ) -> Result[ResponseModelT]:
        """
        Send a PATCH request to partially update an existing resource.

        PATCH is used for partial updates to a resource, allowing you to update only
        specific fields without sending the complete resource representation. This is
        more efficient than PUT when you only need to update a few fields.

        Args:
            url: The URL to request (absolute or relative to base_url).
            json: Optional JSON data to send in the request body. Can be a dict or a Pydantic model.
            data: Optional form data to send in the request body.
            response_model: Optional Pydantic model to parse the response into.
            timeout: Optional per-request timeout override (as float seconds or TimeoutConfig).
            **kwargs: Additional arguments to pass to the request method.

        Returns:
            Result object containing the response, parsed data, error, and metrics.
        """
        return await self._serialize_model_data(
            "PATCH",
            url,
            json=json,
            data=data,
            response_model=response_model,
            timeout=timeout,
            **kwargs,
        )

    async def delete(
        self,
        url: str,
        *,
        response_model: Optional[Type[ResponseModelT]] = None,
        timeout: Optional[Union[float, TimeoutConfig, httpx.Timeout]] = None,
        **kwargs: Any,
    ) -> Result[ResponseModelT]:
        """
        Send a DELETE request to remove a resource.

        DELETE is used to request the removal of a resource from the server. The
        operation is idempotent, meaning that making the same DELETE request multiple
        times will have the same effect as making it once.

        Args:
            url: The URL to request (absolute or relative to base_url).
            response_model: Optional Pydantic model to parse the response into.
            timeout: Optional per-request timeout override (as float seconds or TimeoutConfig).
            **kwargs: Additional arguments to pass to the request method.

        Returns:
            Result object containing the response, parsed data, error, and metrics.
        """
        return await self.request(
            "DELETE", url, response_model=response_model, timeout=timeout, **kwargs
        )

    async def head(
        self,
        url: str,
        *,
        timeout: Optional[Union[float, TimeoutConfig, httpx.Timeout]] = None,
        **kwargs: Any,
    ) -> Result[None]:
        """
        Send a HEAD request to retrieve headers without response body.

        HEAD requests are identical to GET requests except that the server MUST NOT
        return a message-body in the response. This is useful for retrieving meta-information
        about a resource without transferring the resource itself, such as checking
        if a resource exists or has been modified.

        Args:
            url: The URL to request (absolute or relative to base_url).
            timeout: Optional per-request timeout override (as float seconds or TimeoutConfig).
            **kwargs: Additional arguments to pass to the request method.

        Returns:
            Result object containing the response headers without body content.
        """
        return await self.request("HEAD", url, timeout=timeout, **kwargs)

    async def options(
        self,
        url: str,
        *,
        timeout: Optional[Union[float, TimeoutConfig, httpx.Timeout]] = None,
        **kwargs: Any,
    ) -> Result[None]:
        """
        Send an OPTIONS request to get information about available communication options.

        The OPTIONS method is used to describe the communication options for the target
        resource. Clients can use it to determine the capabilities of a server, such as
        which HTTP methods are supported for a particular URL or to check for CORS
        preflight requirements.

        Args:
            url: The URL to request (absolute or relative to base_url).
            timeout: Optional per-request timeout override (as float seconds or TimeoutConfig).
            **kwargs: Additional arguments to pass to the request method.

        Returns:
            Result object containing the response with information about available methods.
        """
        return await self.request("OPTIONS", url, timeout=timeout, **kwargs)

    # --- Client Management ---

    def get_middleware(
        self, middleware_type: Type[MiddlewareT]
    ) -> Optional[MiddlewareT]:
        """
        Retrieve an active middleware instance by its type.

        Args:
            middleware_type: The type of middleware to retrieve.

        Returns:
            Middleware instance or None if not found.
        """
        for mw in self._middleware_chain.middleware:
            if isinstance(mw, middleware_type):
                return mw
        return None

    async def export_metrics(
        self, include_trends: bool = False, include_recent: bool = True
    ) -> Dict[str, Any]:
        """
        Export the current metrics.

        This method provides a convenient way to access the current metrics from
        the client's metrics collector. If a metrics exporter was provided during
        client initialization, it will be used to format the metrics; otherwise,
        a temporary DictionaryExporter is created.

        Args:
            include_trends: Whether to include trend analysis across multiple time windows
            include_recent: Whether to include recent metrics (last 5 minutes)

        Returns:
            Dictionary containing formatted metrics
        """
        # If we have a configured metrics exporter, use it
        if self.metrics_exporter:
            # Check if the exporter supports the include_trends/include_recent parameters
            if hasattr(self.metrics_exporter, "export") and callable(
                self.metrics_exporter.export
            ):
                # Check if the export method accepts the parameters we want to pass
                from inspect import signature

                sig = signature(self.metrics_exporter.export)

                if (
                    "include_trends" in sig.parameters
                    and "include_recent" in sig.parameters
                ):
                    return await self.metrics_exporter.export(
                        include_trends=include_trends, include_recent=include_recent
                    )

            # Fall back to basic export if parameters aren't supported
            return await self.metrics_exporter.export()

        # Create a temporary exporter if none configured
        from ..metrics.dictionary_exporter import DictionaryExporter

        temp_exporter = DictionaryExporter(self.metrics_collector)
        return await temp_exporter.export(
            include_trends=include_trends, include_recent=include_recent
        )

    async def get_metrics_summary(self) -> Dict[str, Any]:
        """
        Get a basic summary of current metrics.

        This is a convenience method that returns the raw metrics summary
        directly from the metrics collector without any additional formatting.

        Returns:
            Dictionary containing raw metrics summary
        """
        return await self.metrics_collector.get_summary()

    async def get_metrics_trends(self) -> Dict[str, Any]:
        """
        Get metrics trends across multiple time windows.

        This method provides trend analysis of metrics across various time
        windows (1 minute, 5 minutes, 15 minutes, 1 hour by default) to help
        identify patterns and changes in performance over time.

        Returns:
            Dictionary containing trend analysis data
        """
        return await self.metrics_collector.get_trends()

    async def reset_metrics(self) -> None:
        """
        Reset all metrics to their initial state.

        This method clears all accumulated metrics and resets the collection
        to start from the current time. This can be useful for periodic reporting
        or for isolating metrics between different test scenarios.

        Note: This does not affect the configuration of the metrics collector,
        only the collected data.
        """
        await self.metrics_collector.reset()

    async def close(self) -> None:
        """
        Close the underlying HTTP client transport and release resources.

        This method ensures proper cleanup of all resources used by the client:
        - Closes the underlying httpx client
        - Shuts down the middleware chain
        - Marks the client as closed to prevent further use

        It's safe to call this method multiple times, as subsequent calls will be no-ops.
        This method is automatically called when using the client as an async context manager.
        """
        if not self._is_closed:
            try:
                # Close httpx client first
                logger.debug("Closing httpx client")
                await self._http_client.aclose()

                # Shut down the middleware chain
                logger.debug("Shutting down middleware chain")
                await self._middleware_chain.shutdown()

                logger.debug("HTTP client successfully closed")
            except Exception as e:
                # Log but don't re-raise to ensure all resources get cleanup attempts
                logger.error(f"Error during client close: {e}")
            finally:
                # Always mark as closed, even if there was an error
                self._is_closed = True

    async def __aenter__(self) -> "Client":
        """Support for async context manager."""
        # Initialize the middleware chain when entering the context
        await self._middleware_chain.initialize({"client_config": self.config})
        return self

    async def __aexit__(
        self,
        exc_type: Optional[Type[BaseException]],
        exc_val: Optional[BaseException],
        exc_tb: Optional[TracebackType],
    ) -> None:
        """Cleanup when exiting async context manager."""
        await self.close()


class _MiddlewareFactory:
    """
    Factory class for creating and configuring middleware components.

    This class encapsulates the logic for creating middleware instances based on
    client configuration. It provides a cleaner approach to middleware chain
    construction by following the factory pattern.
    """

    def __init__(self, client: "Client"):
        """
        Initialize the middleware factory.

        Args:
            client: The Client instance owning this factory.
        """
        self.client = client
        self.config = client.config
        self.client_id = client._client_id
        self.metrics_collector = client.metrics_collector

    def create_middleware_chain(self) -> List[Middleware]:
        """
        Create and configure the complete middleware chain based on client configuration.

        Returns:
            A list of configured middleware components in the correct execution order.
        """
        # Middleware components in their execution order
        middleware_chain: List[Middleware] = []

        # Create and add each middleware if enabled
        # 1. Metrics middleware should always be first
        middleware_chain.append(self._create_metrics_middleware())

        # 2. Add optional middleware based on configuration
        self._add_if_enabled(middleware_chain, self._create_cache_middleware)
        self._add_if_enabled(middleware_chain, self._create_circuit_breaker_middleware)
        self._add_if_enabled(middleware_chain, self._create_rate_limit_middleware)
        self._add_if_enabled(middleware_chain, self._create_retry_middleware)

        return middleware_chain

    def _add_if_enabled(
        self,
        middleware_chain: List[Middleware],
        middleware_creator: Callable[[], Optional[Middleware]],
    ) -> None:
        """
        Add middleware to chain if its creator returns a non-None value.

        Args:
            middleware_chain: Chain to append to
            middleware_creator: Function that creates middleware if enabled
        """
        middleware = middleware_creator()
        if middleware:
            middleware_chain.append(middleware)

    def _create_metrics_middleware(self) -> MetricsMiddleware:
        """
        Create the metrics middleware instance.

        Returns:
            Configured MetricsMiddleware instance.
        """
        logger.debug("Creating metrics middleware")
        return MetricsMiddleware(
            config=self.config.metrics, metrics_collector=self.metrics_collector
        )

    def _create_cache_middleware(self) -> Optional[CacheMiddleware]:
        """
        Create cache middleware if enabled in configuration.

        Returns:
            CacheMiddleware instance or None if disabled.
        """
        if not (self.config.cache and self.config.cache.enabled):
            return None

        if not self.config.cache.backend:
            raise ValueError("Cache middleware enabled but no cache backend configured")

        cache_backend = self.client._create_cache_backend()
        logger.info(
            f"Cache middleware enabled with {self.config.cache.backend.backend_type} backend"
        )

        return CacheMiddleware(
            config=self.config.cache,
            cache_backend=cache_backend,
        )

    def _create_circuit_breaker_middleware(self) -> Optional[CircuitBreakerMiddleware]:
        """
        Create circuit breaker middleware if enabled in configuration.

        Returns:
            CircuitBreakerMiddleware instance or None if disabled.
        """
        if not (self.config.circuit_breaker and self.config.circuit_breaker.enabled):
            return None

        logger.info("Circuit breaker middleware enabled")
        return CircuitBreakerMiddleware(
            config=self.config.circuit_breaker,
            client_id=self.client_id,
        )

    def _create_rate_limit_middleware(self) -> Optional[RateLimitMiddleware]:
        """
        Create rate limit middleware if enabled in configuration.

        Returns:
            RateLimitMiddleware instance or None if disabled.
        """
        if not (self.config.rate_limit and self.config.rate_limit.enabled):
            return None

        logger.info(
            f"Rate limit middleware enabled: {self.config.rate_limit.calls_per_second} req/s"
        )
        return RateLimitMiddleware(
            config=self.config.rate_limit,
            client_id=self.client_id,
        )

    def _create_retry_middleware(self) -> Optional[RetryMiddleware]:
        """
        Create retry middleware if enabled in configuration.

        Returns:
            RetryMiddleware instance or None if disabled.
        """
        if not self.config.retry:
            return None

        logger.info(
            f"Retry middleware enabled: max {self.config.retry.max_retries} retries"
        )
        return RetryMiddleware(
            config=self.config.retry,
        )