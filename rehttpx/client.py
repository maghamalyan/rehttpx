"""
Client module providing the core AsyncHTTPClient for making HTTP requests.

This module contains the main AsyncHTTPClient class which serves as the primary interface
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
from . import logging as http_logging
from .cache import CacheBackend
from .config import ClientConfig, MemoryCacheOptions, RedisCacheOptions, TimeoutConfig
from .errors import (
    HttpConnectionError,
    ErrorHandler,
    HTTPError,
    RequestTimeoutError,
    SimpleRequest,
    ValidationError,
    SimpleResponse,
)
from .metrics import MetricsCollector, MetricsExporter
from .middleware import (
    CacheMiddleware,
    MetricsMiddleware,
    CircuitBreakerMiddleware,
    RateLimitMiddleware,
    RetryMiddleware,
)
from .middleware.base import Middleware
from .models import Request, RequestContext, Response, Result

logger = logging.getLogger("rehttpx")

# Type variables for middleware and models
MiddlewareT = TypeVar("MiddlewareT", bound=Middleware)  # For middleware retrieval
ResponseModelT = TypeVar(
    "ResponseModelT", bound=BaseModel
)  # For response model parsing


class AsyncHTTPClient:
    """
    The main asynchronous HTTP client class for making HTTP requests.

    AsyncHTTPClient is a flexible, middleware-based HTTP client built on top of httpx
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
    from rehttpx import AsyncHTTPClient, ClientConfig

    async def main():
        # Create a client with default configuration
        config = ClientConfig(base_url="https://api.example.com")
        async with AsyncHTTPClient(config=config) as client:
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
    _middleware_chain: List[Middleware]  # Ordered list of middleware components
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
        Initializes the AsyncHTTPClient.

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
    ) -> List[Middleware]:
        """
        Build the middleware chain based on configuration.

        Args:
            override_middlewares: Optional custom middleware list to use instead of config-based.

        Returns:
            List of configured middleware components.
        """
        if override_middlewares is not None:
            logger.info(
                f"Using {len(override_middlewares)} custom middleware components"
            )
            return override_middlewares

        # Create middleware chain using factory pattern
        middleware_factory = self._get_middleware_factory()
        middleware_chain = middleware_factory.create_middleware_chain()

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
            from .cache.memory import MemoryCacheBackend

            return MemoryCacheBackend(self.config.cache.backend)

        elif cache_backend_type == "redis" and isinstance(
            self.config.cache.backend, RedisCacheOptions
        ):
            from .cache.redis_cache import RedisCacheBackend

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

        Examples:
            Basic GET request:
            ```python
            result = await client.request("GET", "https://api.example.com/users")
            if result.error:
                print(f"Error: {result.error}")
            else:
                print(f"Status code: {result.response.status_code}")
                print(f"Response body: {result.response.text}")
            ```

            POST request with JSON data and response parsing:
            ```python
            class UserResponse(BaseModel):
                id: int
                name: str
                email: str

            result = await client.request(
                "POST",
                "/users",
                json={"name": "John Doe", "email": "john@example.com"},
                response_model=UserResponse
            )

            if not result.error:
                user = result.data  # Parsed UserResponse instance
                print(f"Created user with ID: {user.id}")
            ```

            Custom timeout and error handling:
            ```python
            result = await client.request(
                "GET",
                "/slow-endpoint",
                timeout=30.0,  # 30 second timeout
                raise_for_status=False  # Don't raise exceptions for HTTP errors
            )
            ```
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
        1. Processing the request through middleware
        2. Making the actual HTTP request
        3. Processing any response through middleware
        4. Creating the result object
        5. Handling errors according to configuration
        6. Parsing responses into models if requested
        7. Recording metrics

        The pipeline may be short-circuited at various points:
        - If a request middleware provides a response
        - If an error occurs during middleware or HTTP request processing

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

        # Process request through middleware chain
        logger.debug(
            f"[{context.request_id}] Processing request through middleware chain ({len(self._middleware_chain)} middlewares)"
        )
        pipeline_start_time = time.monotonic()
        await self._process_request_middleware(context)

        # Log middleware short-circuit or continue with HTTP request
        if context.response is not None:
            logger.debug(
                f"[{context.request_id}] Request short-circuited by middleware (response provided)"
            )
        elif context.error is not None:
            logger.debug(
                f"[{context.request_id}] Request halted by middleware (error set)"
            )
        else:
            # Make HTTP request if not short-circuited by middleware
            logger.debug(
                f"[{context.request_id}] No short-circuit, proceeding with HTTP request"
            )
            await self._make_http_request(context, kwargs)

        # Process response through middleware chain if we have a response
        if context.response is not None:
            logger.debug(
                f"[{context.request_id}] Processing response ({context.response.status_code}) through middleware chain"
            )
            await self._run_response_middleware(context)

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
            from .logging import _mask_sensitive_values, DEFAULT_SENSITIVE_HEADERS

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

    async def _process_request_middleware(self, context: RequestContext) -> None:
        """
        Process the request through the middleware chain.

        Args:
            context: The request context to process.
        """
        middleware_count = len(self._middleware_chain)
        logger.debug(
            f"[{context.request_id}] Beginning request middleware processing chain ({middleware_count} middlewares)"
        )

        for i, middleware in enumerate(self._middleware_chain, 1):
            middleware_name = middleware.__class__.__name__
            try:
                logger.debug(
                    f"[{context.request_id}] Processing request in middleware [{i}/{middleware_count}]: {middleware_name}"
                )
                middleware_start = time.monotonic()

                context = await middleware.process_request(context)

                # Log middleware processing time
                middleware_duration = (time.monotonic() - middleware_start) * 1000
                logger.debug(
                    f"[{context.request_id}] Completed {middleware_name} request processing in {middleware_duration:.2f}ms"
                )

                # Check if middleware short-circuited the request
                if context.response is not None:
                    logger.debug(
                        f"[{context.request_id}] Middleware {middleware_name} short-circuited the request "
                        f"with status {context.response.status_code}"
                    )
                    http_logging.log_middleware_event(
                        context.request_id,
                        middleware_name,
                        "short_circuit",
                        {"url": context.request.url},
                    )
                    break
                elif context.error is not None:
                    logger.debug(
                        f"[{context.request_id}] Middleware {middleware_name} set error: {type(context.error).__name__}"
                    )
                    break

            except Exception as e:
                logger.debug(
                    f"[{context.request_id}] Exception in middleware {middleware_name}: {type(e).__name__}: {str(e)}"
                )
                await self._handle_middleware_exception(context, middleware, e)
                break

        logger.debug(
            f"[{context.request_id}] Request middleware chain processing completed"
        )

    async def _handle_middleware_exception(
        self, context: RequestContext, middleware: Middleware, exception: Exception
    ) -> None:
        """
        Handle exceptions raised during middleware processing.

        This method processes exceptions raised by middleware components, wrapping
        them in appropriate HTTPError types if needed, adding context information,
        and then passing them through the exception middleware chain for possible
        recovery or additional processing.

        Args:
            context: The request context.
            middleware: The middleware that raised the exception.
            exception: The exception that was raised.
        """
        middleware_name = middleware.__class__.__name__

        # Check if the exception is already an HTTPError
        if isinstance(exception, HTTPError):
            # Already an HTTPError - use it directly
            context.error = exception

            # Add additional details about the middleware
            if "middleware" not in exception.details:
                exception.details["middleware"] = middleware_name

            # Log with details from the HTTPError
            http_logging.log_middleware_event(
                context.request_id,
                middleware_name,
                "error",
                {
                    "error_type": type(exception).__name__,
                    "message": str(exception),
                    "status_code": getattr(exception, "status_code", None),
                    "details": exception.details,
                },
            )
        else:
            # Convert generic exception to HTTPError for consistent error handling
            simple_request = SimpleRequest(
                method=context.request.method, url=context.request.url
            )

            # Create an appropriate HTTPError with the original exception as the cause
            context.error = HTTPError(
                message=f"Error in {middleware_name} middleware: {str(exception)}",
                request=simple_request,
                original_error=exception,
                details={
                    "middleware": middleware_name,
                    "error_type": type(exception).__name__,
                    "stage": "request_processing",
                },
            )

            # Log the wrapped exception
            http_logging.log_middleware_event(
                context.request_id,
                middleware_name,
                "error",
                {
                    "error_type": type(exception).__name__,
                    "message": str(exception),
                    "wrapped_as": "HTTPError",
                },
            )

        # Run exception middleware to potentially handle the error
        logger.debug(
            f"[{context.request_id}] Running exception middleware chain for error: {type(context.error).__name__}"
        )
        await self._run_exception_middleware(context)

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

    async def _run_response_middleware(self, context: RequestContext) -> None:
        """
        Run response middleware chain in reverse order.

        This method processes the HTTP response through the middleware chain in
        reverse order (from last to first middleware), allowing each component
        to modify or react to the response before it's returned to the caller.

        If any middleware raises an exception, it's properly wrapped as an HTTPError
        with contextual information and propagated through the exception middleware
        chain for potential recovery.

        Args:
            context: The request context.
        """
        # Get status code and response size for logging
        status_code = context.response.status_code if context.response else "N/A"
        response_size = (
            len(context.response.content)
            if context.response and context.response.content
            else 0
        )

        middleware_count = len(self._middleware_chain)
        logger.debug(
            f"[{context.request_id}] Beginning response middleware processing chain in reverse order "
            f"({middleware_count} middlewares) - Status: {status_code}, Size: {response_size} bytes"
        )

        for i, middleware in enumerate(reversed(self._middleware_chain), 1):
            middleware_name = middleware.__class__.__name__
            try:
                # Log middleware response processing start with detailed information
                logger.debug(
                    f"[{context.request_id}] Processing response in middleware [{i}/{middleware_count}]: "
                    f"{middleware_name} - Status: {status_code}"
                )

                # Time the middleware execution
                middleware_start = time.monotonic()

                # Process response through this middleware
                context = await middleware.process_response(context)

                # Log middleware processing time
                middleware_duration = (time.monotonic() - middleware_start) * 1000
                logger.debug(
                    f"[{context.request_id}] Completed {middleware_name} response processing in {middleware_duration:.2f}ms"
                )

                # Check if response was modified
                new_status = context.response.status_code if context.response else "N/A"
                if new_status != status_code:
                    logger.debug(
                        f"[{context.request_id}] Middleware {middleware_name} changed response status: "
                        f"{status_code} → {new_status}"
                    )
                    status_code = new_status

                # Break if response has been replaced with an error
                if context.error is not None:
                    logger.debug(
                        f"[{context.request_id}] {middleware_name} set error, breaking response chain: "
                        f"{type(context.error).__name__}"
                    )
                    await self._run_exception_middleware(context)
                    break

            except Exception as e:
                # Log the exception with detailed information
                logger.debug(
                    f"[{context.request_id}] Exception in {middleware_name} response processing: "
                    f"{type(e).__name__}: {str(e)}"
                )

                # Handle exception from response middleware
                if isinstance(e, HTTPError):
                    # Already an HTTPError - use it directly
                    context.error = e

                    # Add middleware details if not present
                    if "middleware" not in e.details:
                        e.details["middleware"] = middleware_name
                    if "stage" not in e.details:
                        e.details["stage"] = "response_processing"
                else:
                    # Convert to HTTPError for consistent error handling
                    simple_request = SimpleRequest(
                        method=context.request.method, url=context.request.url
                    )

                    # Create response object if we have one to reference in the error
                    simple_response = None
                    if context.response:
                        simple_response = SimpleResponse(
                            status_code=context.response.status_code,
                            content=context.response.content,
                        )

                    # Create an HTTPError with detailed context
                    context.error = HTTPError(
                        message=f"Error in {middleware_name} response processing: {str(e)}",
                        request=simple_request,
                        response=simple_response,
                        original_error=e,
                        details={
                            "middleware": middleware_name,
                            "error_type": type(e).__name__,
                            "stage": "response_processing",
                        },
                    )

                # Log the error
                http_logging.log_middleware_event(
                    context.request_id,
                    middleware_name,
                    "error",
                    {
                        "phase": "response_processing",
                        "error_type": type(e).__name__,
                        "message": str(e),
                        "status_code": context.response.status_code
                        if context.response
                        else None,
                    },
                )

                # Run exception middleware to potentially recover from the error
                logger.debug(
                    f"[{context.request_id}] Running exception middleware for response processing error: "
                    f"{type(context.error).__name__}"
                )
                await self._run_exception_middleware(context)
                break

        logger.debug(
            f"[{context.request_id}] Response middleware chain processing completed - "
            f"Final status: {context.response.status_code if context.response else 'No response'}"
        )

    async def _run_exception_middleware(self, context: RequestContext) -> None:
        """
        Run exception middleware chain in reverse order.

        This method runs the exception processing chain through middleware in reverse
        order, allowing middleware components to handle or transform errors. If a
        middleware successfully handles an error (by clearing context.error), the
        chain is broken at that point. If a middleware itself raises an exception
        while handling an error, this is captured and logged but will not trigger
        further exception processing to avoid infinite recursion.

        Args:
            context: The request context.
        """
        if context.error is None:
            logger.debug(
                f"[{context.request_id}] No error present, skipping exception middleware"
            )
            return

        original_error_type = type(context.error).__name__
        original_error_msg = str(context.error)
        logger.debug(
            f"[{context.request_id}] Processing error through exception middleware chain: "
            f"{original_error_type}: {original_error_msg[:100]}{'...' if len(original_error_msg) > 100 else ''}"
        )

        # Count middlewares for logging and tracking
        middleware_count = len(self._middleware_chain)

        # Track error transformations for logging
        error_transformations = []

        for i, middleware in enumerate(reversed(self._middleware_chain), 1):
            middleware_name = middleware.__class__.__name__

            try:
                logger.debug(
                    f"[{context.request_id}] Processing exception in middleware [{i}/{middleware_count}]: "
                    f"{middleware_name}"
                )
                middleware_start = time.monotonic()

                # Get error details before processing for comparison
                before_error_type = (
                    type(context.error).__name__ if context.error else None
                )

                # Try to handle the exception with this middleware
                context = await middleware.process_exception(context)

                # Log middleware processing time
                middleware_duration = (time.monotonic() - middleware_start) * 1000
                logger.debug(
                    f"[{context.request_id}] Completed {middleware_name} exception processing in {middleware_duration:.2f}ms"
                )

                # Check if middleware successfully handled the exception
                if context.error is None:
                    logger.debug(
                        f"[{context.request_id}] {middleware_name} successfully handled the {original_error_type} exception"
                    )

                    # Log recovery event
                    http_logging.log_middleware_event(
                        context.request_id,
                        middleware_name,
                        "recovery",
                        {"original_error_type": original_error_type},
                    )
                    break

                # Check if the error was transformed to a different type
                current_error_type = type(context.error).__name__
                if current_error_type != before_error_type:
                    error_transformation = f"{before_error_type} → {current_error_type}"
                    error_transformations.append(error_transformation)

                    logger.debug(
                        f"[{context.request_id}] {middleware_name} transformed error: {error_transformation}"
                    )

            except Exception as e:
                # A new exception occurred during exception handling
                # This is a serious issue that indicates a bug in the middleware
                exception_msg = f"{type(e).__name__}: {str(e)}"
                logger.error(
                    f"[{context.request_id}] Serious error in {middleware_name} exception handler: {exception_msg}",
                    exc_info=True,
                )

                # Create a new HTTPError that wraps both exceptions
                prev_error = context.error

                # Replace the error with the exception handler error
                # But preserve information about the original error
                if isinstance(e, HTTPError):
                    # Use the HTTPError directly, but ensure it references the original
                    context.error = e
                    if not e.original_error and prev_error:
                        e.details["previous_error"] = (
                            f"{type(prev_error).__name__}: {str(prev_error)}"
                        )
                else:
                    # We got a generic exception - create an HTTPError wrapper
                    simple_request = SimpleRequest(
                        method=context.request.method, url=context.request.url
                    )

                    # Build detailed error state to help debug middleware issues
                    context.error = HTTPError(
                        message=f"Error in {middleware_name} exception handler: {str(e)}",
                        request=simple_request,
                        original_error=e,
                        details={
                            "middleware": middleware_name,
                            "error_type": type(e).__name__,
                            "previous_error": f"{type(prev_error).__name__}: {str(prev_error)}",
                            "stage": "exception_handling",
                            "critical": True,
                        },
                    )

                # Log the exception in exception handler
                http_logging.log_middleware_event(
                    context.request_id,
                    middleware_name,
                    "error",
                    {
                        "phase": "exception_handling",
                        "error_type": type(e).__name__,
                        "message": str(e),
                        "previous_error": f"{type(prev_error).__name__}: {str(prev_error)}",
                        "critical": True,
                    },
                )

                # We don't attempt further exception processing to avoid infinite recursion
                break

        # Log error transformation chain if any occurred
        if error_transformations:
            logger.debug(
                f"[{context.request_id}] Error transformation chain: {' → '.join(error_transformations)}"
            )

        # Log final error state
        if context.error is None:
            logger.debug(
                f"[{context.request_id}] Exception processing complete - Error recovered"
            )
        else:
            final_error_type = type(context.error).__name__
            logger.debug(
                f"[{context.request_id}] Exception processing complete - Final error: {final_error_type}"
            )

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

        Examples:
            Basic GET request:
            ```python
            # Get a list of users
            result = await client.get("/users")
            if result.response:
                print(f"Status: {result.response.status_code}")
                users = result.response.json()
                print(f"Retrieved {len(users)} users")
            ```

            GET with query parameters:
            ```python
            # Search for users with query parameters
            result = await client.get(
                "/users/search",
                params={"name": "John", "status": "active"}
            )
            ```

            GET with response model parsing:
            ```python
            from pydantic import BaseModel

            class User(BaseModel):
                id: int
                name: str
                email: str

            # Get a user by ID and parse into a User model
            user_id = 123
            result = await client.get(f"/users/{user_id}", response_model=User)

            if not result.error:
                user = result.data  # Typed as User
                print(f"Retrieved user: {user.name} ({user.email})")
            ```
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

        Examples:
            POST with JSON data:
            ```python
            # Create a new user
            result = await client.post(
                "/users",
                json={
                    "name": "Jane Smith",
                    "email": "jane@example.com",
                    "age": 28
                }
            )

            if result.response and result.response.is_success:
                user_id = result.response.json().get("id")
                print(f"Created user with ID: {user_id}")
            ```

            POST with a Pydantic model:
            ```python
            from pydantic import BaseModel

            class UserCreate(BaseModel):
                name: str
                email: str
                age: int

            new_user = UserCreate(
                name="John Doe",
                email="john@example.com",
                age=35
            )

            result = await client.post("/users", json=new_user)
            ```

            POST with form data:
            ```python
            # Submit form data
            result = await client.post(
                "/contact",
                data={
                    "name": "John Doe",
                    "message": "Hello, world!"
                }
            )
            ```

            POST with file upload:
            ```python
            # Upload a file
            with open("document.pdf", "rb") as f:
                files = {"file": ("document.pdf", f, "application/pdf")}
                result = await client.post("/upload", files=files)
            ```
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

        Examples:
            PUT to update a resource completely:
            ```python
            # Update a user (replace all fields)
            user_id = 123
            result = await client.put(
                f"/users/{user_id}",
                json={
                    "id": user_id,
                    "name": "Jane Smith",
                    "email": "jane.updated@example.com",
                    "age": 29,
                    "role": "admin"
                }
            )
            ```

            PUT with a Pydantic model:
            ```python
            from pydantic import BaseModel

            class UserUpdate(BaseModel):
                id: int
                name: str
                email: str
                age: int
                role: str

            updated_user = UserUpdate(
                id=123,
                name="John Doe",
                email="john.updated@example.com",
                age=36,
                role="editor"
            )

            result = await client.put(f"/users/{updated_user.id}", json=updated_user)
            ```

            PUT with response model parsing:
            ```python
            class User(BaseModel):
                id: int
                name: str
                email: str
                updated_at: datetime

            # Update a field and get the updated resource
            result = await client.put(
                "/users/123",
                json={"name": "Updated Name", "email": "new.email@example.com"},
                response_model=User
            )

            if result.data:
                print(f"User updated at: {result.data.updated_at}")
            ```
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

        Examples:
            PATCH to update specific fields:
            ```python
            # Update only a user's email
            user_id = 123
            result = await client.patch(
                f"/users/{user_id}",
                json={"email": "new.email@example.com"}
            )
            ```

            PATCH with a Pydantic model (partial):
            ```python
            from pydantic import BaseModel

            class UserPartialUpdate(BaseModel):
                name: Optional[str] = None
                email: Optional[str] = None

            update_data = UserPartialUpdate(email="updated.email@example.com")
            result = await client.patch(f"/users/123", json=update_data)
            ```

            PATCH with response model:
            ```python
            class User(BaseModel):
                id: int
                name: str
                email: str
                updated_at: datetime

            # Update a field and get the updated resource
            result = await client.patch(
                "/users/123",
                json={"status": "inactive"},
                response_model=User
            )

            if result.data:
                print(f"User updated at: {result.data.updated_at}")
            ```

            PATCH with JSON Merge Patch format (RFC 7396):
            ```python
            # Update nested fields using JSON Merge Patch
            result = await client.patch(
                "/users/123",
                json={
                    "settings": {
                        "notifications": {
                            "email": False,
                            "sms": True
                        }
                    }
                }
            )
            ```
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

        Examples:
            Basic DELETE request:
            ```python
            # Delete a user by ID
            user_id = 123
            result = await client.delete(f"/users/{user_id}")

            if result.response and result.response.is_success:
                print(f"User {user_id} successfully deleted")
            ```

            DELETE with query parameters:
            ```python
            # Delete all users with a specific role
            result = await client.delete(
                "/users",
                params={"role": "guest", "created_before": "2023-01-01"}
            )
            ```

            DELETE with response parsing:
            ```python
            class DeletionResponse(BaseModel):
                success: bool
                affected_count: int

            result = await client.delete(
                "/users/bulk",
                json={"ids": [1, 2, 3]},
                response_model=DeletionResponse
            )

            if result.data:
                print(f"Deleted {result.data.affected_count} users")
            ```

            Handling DELETE errors:
            ```python
            result = await client.delete("/users/123")

            if result.error:
                if isinstance(result.error, NotFoundError):
                    print("User not found")
                elif isinstance(result.error, ForbiddenError):
                    print("You don't have permission to delete this user")
                else:
                    print(f"Error: {result.error}")
            ```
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

        Examples:
            Check if a resource exists:
            ```python
            # Check if a file exists without downloading it
            result = await client.head("/files/large-report.pdf")

            if result.response and result.response.is_success:
                print("File exists")
            else:
                print("File not found")
            ```

            Get resource metadata:
            ```python
            # Get file size and content type
            result = await client.head("/files/document.pdf")

            if result.response and result.response.is_success:
                content_length = result.response.headers.get("content-length")
                content_type = result.response.headers.get("content-type")

                print(f"File size: {content_length} bytes")
                print(f"Content type: {content_type}")
            ```

            Check if a resource has been modified:
            ```python
            # Check if a resource has been modified since a specific time
            last_modified = "Wed, 21 Oct 2023 07:28:00 GMT"

            result = await client.head(
                "/api/data",
                headers={"If-Modified-Since": last_modified}
            )

            if result.response.status_code == 304:  # Not Modified
                print("Resource has not been modified")
            elif result.response.is_success:
                print("Resource has been modified")
            ```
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

        Examples:
            Check supported methods:
            ```python
            # Check which HTTP methods are supported for a resource
            result = await client.options("/api/users")

            if result.response and result.response.is_success:
                # The Allow header lists supported methods
                allow_header = result.response.headers.get("Allow")
                if allow_header:
                    print(f"Supported methods: {allow_header}")
                    # Example output: "Supported methods: GET, POST, PUT, DELETE"

                # CORS headers may also be present
                cors_methods = result.response.headers.get("Access-Control-Allow-Methods")
                if cors_methods:
                    print(f"CORS allowed methods: {cors_methods}")
            ```

            CORS preflight request:
            ```python
            # Perform a CORS preflight request with specific headers
            result = await client.options(
                "/api/users",
                headers={
                    "Origin": "https://example.com",
                    "Access-Control-Request-Method": "POST",
                    "Access-Control-Request-Headers": "Content-Type, Authorization"
                }
            )

            if result.response and result.response.is_success:
                # Check CORS response headers
                allowed_origin = result.response.headers.get("Access-Control-Allow-Origin")
                allowed_headers = result.response.headers.get("Access-Control-Allow-Headers")
                allowed_methods = result.response.headers.get("Access-Control-Allow-Methods")

                print(f"Allowed origin: {allowed_origin}")
                print(f"Allowed headers: {allowed_headers}")
                print(f"Allowed methods: {allowed_methods}")
            ```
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
        for mw in self._middleware_chain:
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
        from .metrics.dictionary_exporter import DictionaryExporter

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
        - Closes any cache backends used by middleware
        - Marks the client as closed to prevent further use

        It's safe to call this method multiple times, as subsequent calls will be no-ops.
        This method is automatically called when using the client as an async context manager.
        """
        if not self._is_closed:
            try:
                # Close httpx client first
                logger.debug("Closing httpx client")
                await self._http_client.aclose()

                # Close all middleware components that need cleanup

                # 1. Close cache backend if present
                cache_mw = self.get_middleware(CacheMiddleware)
                if cache_mw and hasattr(cache_mw, "close_backend"):
                    logger.debug("Closing cache backend")
                    await cache_mw.close_backend()

                # Add any future middleware cleanup here as needed

                logger.debug("HTTP client successfully closed")
            except Exception as e:
                # Log but don't re-raise to ensure all resources get cleanup attempts
                logger.error(f"Error during client close: {e}")
            finally:
                # Always mark as closed, even if there was an error
                self._is_closed = True

    async def __aenter__(self) -> "AsyncHTTPClient":
        """Support for async context manager."""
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

    def __init__(self, client: "AsyncHTTPClient"):
        """
        Initialize the middleware factory.

        Args:
            client: The AsyncHTTPClient instance owning this factory.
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
