"""
Core data models for the rehttpx library.

This module defines the primary data structures used throughout the library:
- Request: Internal representation of an outgoing HTTP request
- Response: Internal representation of a received HTTP response
- RequestContext: Container for request state that's passed through middleware
- RequestMetrics: Collection of metrics gathered during request processing
- Result: Standard return type that encapsulates the outcome of a client request

All models use Pydantic for validation and serialization/deserialization support.
The models provide properties and methods for common operations while ensuring
type safety and consistent behavior.
"""

import datetime
import time
import uuid
from typing import Any, Dict, List, Optional, TypeVar, Generic, Union
from httpx import codes

from pydantic import BaseModel, Field, HttpUrl, field_validator

from rehttpx.metrics import MetricsCollector


class Request(BaseModel):
    """Internal representation of an outgoing HTTP request.

    This class represents the core request model used throughout the rehttpx library.
    It captures all the essential properties of an HTTP request including method, URL,
    headers, parameters, and content body.

    Attributes:
        method: HTTP method (GET, POST, PUT, etc.)
        url: Target URL as a Pydantic HttpUrl object for validation
        headers: HTTP headers as key-value pairs
        params: Query parameters as key-value pairs
        content: Request body content as string or bytes
        config: Runtime configuration options specific to this request

    Examples:
        Creating a basic GET request:
        ```python
        request = Request(
            method="GET",
            url="https://api.example.com/users"
        )
        ```

        Creating a POST request with JSON body:
        ```python
        request = Request(
            method="POST",
            url="https://api.example.com/users",
            headers={"Content-Type": "application/json"},
            content='{"name": "John Doe", "email": "john@example.com"}'
        )
        ```

        Creating a request with query parameters:
        ```python
        request = Request(
            method="GET",
            url="https://api.example.com/search",
            params={"q": "python", "limit": 10}
        )
        ```
    """

    method: str = Field(
        ...,
        description="HTTP method (GET, POST, PUT, etc.)",
        examples=["GET", "POST", "PUT", "DELETE", "PATCH", "HEAD", "OPTIONS"],
    )
    url: HttpUrl = Field(
        ..., description="Target URL as a Pydantic HttpUrl object for validation"
    )
    headers: Dict[str, str] = Field(
        default_factory=dict, description="HTTP headers as key-value pairs"
    )
    params: Optional[Dict[str, Any]] = Field(
        default=None, description="Query parameters to include in the request"
    )
    content: Optional[Union[str, bytes]] = Field(
        default=None, description="Request body content as string or bytes"
    )
    config: Dict[str, Any] = Field(
        default_factory=dict,
        description="Runtime configuration options specific to this request",
    )

    @property
    def url_str(self) -> str:
        """Get the URL as a string instead of HttpUrl object.

        Returns:
            String representation of the request URL
        """
        return str(self.url)

    @property
    def content_length(self) -> Optional[int]:
        """Get the content length in bytes.

        Returns:
            Content length in bytes or None if no content
        """
        if self.content is None:
            return None
        if isinstance(self.content, str):
            return len(self.content.encode("utf-8"))
        return len(self.content)

    @field_validator("method")
    @classmethod
    def validate_method(cls, value: str) -> str:
        """Validate and normalize the HTTP method.

        Args:
            value: The HTTP method to validate

        Returns:
            Uppercase HTTP method

        Raises:
            ValueError: If the method is invalid or empty
        """
        if not value:
            raise ValueError("HTTP method cannot be empty")

        # Convert to uppercase
        method = value.upper()

        # Check if it's a standard method
        standard_methods = {
            "GET",
            "POST",
            "PUT",
            "DELETE",
            "PATCH",
            "HEAD",
            "OPTIONS",
            "TRACE",
            "CONNECT",
        }
        if method in standard_methods:
            return method

        # Allow non-standard methods, but log a warning
        import logging

        logging.getLogger("rehttpx").warning(f"Non-standard HTTP method: {method}")
        return method

    @field_validator("url", mode="before")
    @classmethod
    def validate_url(cls, value):
        """Convert string URLs to Pydantic HttpUrl objects.

        Args:
            value: The URL value to validate

        Returns:
            Validated HttpUrl object

        Raises:
            ValidationError: If the URL is invalid
        """
        if isinstance(value, str):
            # Handle empty or invalid URLs gracefully
            if not value:
                raise ValueError("URL cannot be empty")
            return HttpUrl(value)
        return value

    @field_validator("headers")
    @classmethod
    def normalize_headers(cls, value: Dict[str, str]) -> Dict[str, str]:
        """Normalize header names and validate values.

        Args:
            value: The headers dictionary

        Returns:
            Normalized headers dictionary

        Raises:
            ValueError: If any header value is invalid
        """
        if not value:
            return {}

        normalized = {}
        for name, header_value in value.items():
            # Convert header name to lowercase for consistency
            norm_name = name.lower()

            # Validate header value
            if header_value is None:
                raise ValueError(f"Header value for '{name}' cannot be None")

            # Convert to string if it's not already
            if not isinstance(header_value, str):
                header_value = str(header_value)

            normalized[norm_name] = header_value

        return normalized


class Response(BaseModel):
    """Internal representation of a received HTTP response.

    This class encapsulates all information about an HTTP response, including status code,
    headers, content body, and timing information. It also provides convenient properties
    for common operations like checking status categories, accessing response text, and
    parsing JSON.

    Attributes:
        status_code: HTTP status code (e.g., 200, 404, 500)
        headers: HTTP response headers as key-value pairs
        content: Raw response body as bytes
        encoding: Character encoding of the response (detected or specified)
        http_version: HTTP protocol version (e.g., "1.1")
        elapsed: Time taken for the request to complete
        request: The original Request object that led to this Response
        history: List of redirect Response objects if redirects were followed

    Examples:
        Creating a simple success response:
        ```python
        response = Response(
            status_code=200,
            content=b'{"success": true}',
            headers={"Content-Type": "application/json"},
            request=request  # Original request object
        )
        ```

        Checking response status:
        ```python
        if response.is_success:
            data = response.json()
        elif response.is_client_error:
            handle_client_error(response)
        elif response.is_server_error:
            handle_server_error(response)
        ```

        Working with redirects:
        ```python
        # Get the full redirect chain
        redirect_urls = response.redirect_chain

        # Check if redirects were followed
        if response.redirect_count > 0:
            print(f"Request was redirected {response.redirect_count} times")
            print(f"Original URL: {redirect_urls[0]}")
            print(f"Final URL: {redirect_urls[-1]}")
        ```
    """

    status_code: int = Field(..., description="HTTP status code", ge=100, lt=600)
    headers: Dict[str, str] = Field(
        default_factory=dict, description="HTTP response headers as key-value pairs"
    )
    content: bytes = Field(..., description="Raw response body as bytes")
    encoding: Optional[str] = Field(
        default=None, description="Character encoding of the response"
    )
    http_version: str = Field(default="1.1", description="HTTP protocol version")
    elapsed: datetime.timedelta = Field(
        default_factory=lambda: datetime.timedelta(0),
        description="Time taken for the request to complete",
    )
    request: Request = Field(
        ..., description="The original Request object that led to this Response"
    )
    history: List["Response"] = Field(
        default_factory=list,
        description="List of redirect Response objects if redirects were followed",
    )

    @property
    def text(self) -> str:
        """Get response body as text, using the specified or detected encoding.

        Returns:
            Decoded string representation of the response body

        Raises:
            UnicodeDecodeError: If the content cannot be decoded with the specified encoding
        """
        encoding = self.encoding or "utf-8"
        return self.content.decode(encoding)

    @property
    def is_success(self) -> bool:
        """Check if response status indicates success (2xx range).

        Returns:
            True if status code is in the 200-299 range, False otherwise
        """
        return 200 <= self.status_code < 300

    @property
    def is_redirect(self) -> bool:
        """Check if response status indicates a redirect (3xx range).

        Returns:
            True if status code is in the 300-399 range, False otherwise
        """
        return 300 <= self.status_code < 400

    @property
    def is_client_error(self) -> bool:
        """Check if response status indicates a client error (4xx range).

        Returns:
            True if status code is in the 400-499 range, False otherwise
        """
        return 400 <= self.status_code < 500

    @property
    def is_server_error(self) -> bool:
        """Check if response status indicates a server error (5xx range).

        Returns:
            True if status code is in the 500-599 range, False otherwise
        """
        return 500 <= self.status_code < 600

    @property
    def redirect_chain(self) -> List[str]:
        """Get the complete redirect chain including this response.

        Returns:
            A list of URLs in the redirect chain, starting with the first request
            and ending with the final URL.
        """
        urls = [response.request.url_str for response in self.history]
        urls.append(self.request.url_str)
        return urls

    @property
    def redirect_count(self) -> int:
        """Get the number of redirects that occurred.

        Returns:
            The number of redirects (length of history).
        """
        return len(self.history)

    @property
    def reason_phrase(self) -> str:
        """Get the standard reason phrase for the response status code.

        Returns:
            Standard HTTP reason phrase for the status code (e.g., "OK" for 200)
        """
        return codes.get_reason_phrase(self.status_code)

    def json(self, **kwargs: Any) -> Any:
        """Parse response body as JSON.

        Args:
            **kwargs: Additional arguments to pass to json.loads()

        Returns:
            Parsed JSON data (typically dict or list)

        Raises:
            json.JSONDecodeError: If the response body is not valid JSON
        """
        import json

        return json.loads(self.text, **kwargs)

    @field_validator("status_code")
    @classmethod
    def validate_status_code(cls, value: int) -> int:
        """Validate the HTTP status code.

        Args:
            value: The status code to validate

        Returns:
            The validated status code

        Raises:
            ValueError: If the status code is outside the valid range
        """
        if not 100 <= value < 600:
            raise ValueError(
                f"Invalid HTTP status code: {value}. Must be between 100-599."
            )
        return value

    @field_validator("content")
    @classmethod
    def validate_content(cls, value: bytes) -> bytes:
        """Validate the response content.

        Args:
            value: The content to validate

        Returns:
            The validated content

        Raises:
            ValueError: If the content is None
        """
        if value is None:
            # Return empty bytes instead of raising an error
            return b""
        return value

    @field_validator("encoding")
    @classmethod
    def validate_encoding(cls, value: Optional[str]) -> Optional[str]:
        """Validate the response encoding.

        Args:
            value: The encoding to validate

        Returns:
            The validated encoding

        Raises:
            ValueError: If the encoding is invalid
        """
        if not value:
            return None

        # Check if the encoding is valid
        try:
            "test".encode(value)
            return value
        except LookupError:
            raise ValueError(f"Invalid encoding: {value}")

    @property
    def content_type(self) -> Optional[str]:
        """Get the content type from the Content-Type header.

        Returns:
            The content type or None if not specified
        """
        content_type = self.headers.get("content-type")
        if not content_type:
            return None

        # Strip charset and parameters
        if ";" in content_type:
            content_type = content_type.split(";")[0].strip()

        return content_type

    @property
    def content_length(self) -> int:
        """Get the content length in bytes.

        Returns:
            Content length in bytes
        """
        return len(self.content)


class RequestMetrics(BaseModel):
    """Metrics collected during a single HTTP request lifecycle.

    This class tracks performance metrics and events that occur during the
    processing of an HTTP request, including timings, retries, redirects,
    and middleware-specific information.

    Attributes:
        request_start_time: Timestamp when the request started (monotonic time)
        total_duration_ms: Total time taken for the complete request in milliseconds
        middleware_timings_ms: Time spent in each middleware component in milliseconds
        retry_attempts: Number of retry attempts made for this request
        redirect_count: Number of redirects followed during this request
        was_cached: Whether the response was served from cache
        was_rate_limited: Whether the request was affected by rate limiting
        circuit_breaker_opened: Whether a circuit breaker prevented the request

    Examples:
        Basic usage to track request duration:
        ```python
        metrics = RequestMetrics()
        # ... process request ...
        metrics.total_duration_ms = (time.monotonic() - metrics.request_start_time) * 1000
        ```

        Recording middleware timing:
        ```python
        metrics = RequestMetrics()
        start_time = time.monotonic()
        # ... execute middleware ...
        elapsed_ms = (time.monotonic() - start_time) * 1000
        metrics.middleware_timings_ms["cache_middleware"] = elapsed_ms
        ```

        Analyzing request metrics:
        ```python
        if metrics.retry_attempts > 0:
            print(f"Request was retried {metrics.retry_attempts} times")

        if metrics.was_cached:
            print("Response was served from cache")

        print(f"Total request time: {metrics.total_duration_ms:.2f}ms")
        ```
    """

    request_start_time: float = Field(
        default_factory=time.monotonic,
        description="Timestamp when the request started (monotonic time)",
    )
    total_duration_ms: Optional[float] = Field(
        default=None,
        description="Total time taken for the complete request in milliseconds",
        ge=0,
    )
    middleware_timings_ms: Dict[str, float] = Field(
        default_factory=dict,
        description="Time spent in each middleware component in milliseconds",
    )

    # Middleware specific counts/flags
    retry_attempts: int = Field(
        default=0, description="Number of retry attempts made for this request", ge=0
    )
    redirect_count: int = Field(
        default=0, description="Number of redirects followed during this request", ge=0
    )
    was_cached: bool = Field(
        default=False, description="Whether the response was served from cache"
    )
    was_rate_limited: bool = Field(
        default=False, description="Whether the request was affected by rate limiting"
    )
    circuit_breaker_opened: bool = Field(
        default=False, description="Whether a circuit breaker prevented the request"
    )


class RequestContext(BaseModel):
    """Per-request state container passed through middleware chain.

    This class serves as the primary container for request state that flows through
    the middleware pipeline. It holds the original request, configuration,
    accumulated metrics, and any errors or responses generated during processing.

    Attributes:
        request_id: Unique identifier for this request
        request: The original HTTP request being processed
        config: Client configuration for this request
        start_time: Timestamp when processing started (monotonic time)
        custom_data: Dictionary for middleware components to share data
        metrics: Collection of metrics for this request
        response: HTTP response object (populated after successful processing)
        error: Exception object (populated if an error occurs during processing)
        metrics_collector: Optional metrics collector for recording metrics

    Examples:
        Creating a request context:
        ```python
        context = RequestContext(
            request=Request(method="GET", url="https://api.example.com/users"),
            config=client_config
        )
        ```

        Using context in middleware:
        ```python
        async def process_request(context):
            # Store data for other middleware
            context.custom_data["auth_user_id"] = "user123"

            # Track timing
            start = time.monotonic()
            # ... process ...
            elapsed = (time.monotonic() - start) * 1000
            context.metrics.middleware_timings_ms["auth_middleware"] = elapsed

            return context
        ```

        Handling response or error:
        ```python
        if context.error:
            handle_error(context.error)
        elif context.response:
            process_response(context.response)
        ```
    """

    request_id: str = Field(
        default_factory=lambda: str(uuid.uuid4()),
        description="Unique identifier for this request",
    )
    request: Request = Field(
        ..., description="The original HTTP request being processed"
    )
    config: Any = Field(
        ..., description="Client configuration for this request"
    )  # Any to avoid circular import with ClientConfig
    start_time: float = Field(
        default_factory=time.monotonic,
        description="Timestamp when processing started (monotonic time)",
    )
    custom_data: Dict[str, Any] = Field(
        default_factory=dict,
        description="Dictionary for middleware components to share data",
    )
    metrics: RequestMetrics = Field(
        default_factory=RequestMetrics,
        description="Collection of metrics for this request",
    )
    # Fields populated during the request lifecycle
    response: Optional[Response] = Field(
        default=None,
        description="HTTP response object (populated after successful processing)",
    )
    error: Optional[Exception] = Field(
        default=None,
        description="Exception object (populated if an error occurs during processing)",
    )
    metrics_collector: Optional[MetricsCollector] = Field(
        default=None, description="Optional metrics collector for recording metrics"
    )

    model_config = {"arbitrary_types_allowed": True}

    @field_validator("request_id")
    @classmethod
    def validate_request_id(cls, value: str) -> str:
        """Validate the request ID.

        Args:
            value: The request ID to validate

        Returns:
            The validated request ID

        Raises:
            ValueError: If the request ID is invalid
        """
        if not value:
            # Generate a new UUID if the request ID is empty
            return str(uuid.uuid4())
        return value

    @property
    def has_error(self) -> bool:
        """Check if the context has an error.

        Returns:
            True if an error is present, False otherwise
        """
        return self.error is not None

    @property
    def has_response(self) -> bool:
        """Check if the context has a response.

        Returns:
            True if a response is present, False otherwise
        """
        return self.response is not None

    @property
    def elapsed_ms(self) -> float:
        """Calculate the elapsed time in milliseconds since the start time.

        Returns:
            Elapsed time in milliseconds
        """
        return (time.monotonic() - self.start_time) * 1000

    def update_metrics(self) -> None:
        """Update metrics with the current elapsed time.

        This method is typically called at the end of request processing
        to update the total_duration_ms in the metrics object.
        """
        if self.metrics:
            self.metrics.total_duration_ms = self.elapsed_ms


T = TypeVar("T", bound=(BaseModel | None))


class Result(BaseModel, Generic[T]):
    """Standard return type encapsulating the outcome of a client request.

    This class serves as the unified return type for all client methods,
    providing access to the original request, response data, any errors
    that occurred, and performance metrics.

    The class is generic and can be parametrized with a specific Pydantic model
    that represents the expected response data structure.

    Attributes:
        request: The original request that was sent
        response: The HTTP response received (if successful)
        data: Parsed response data as a Pydantic model (if successful and model provided)
        error: Exception that occurred during processing (if failed)
        metrics: Performance metrics collected during the request

    Examples:
        Creating a Result with successful response:
        ```python
        from pydantic import BaseModel

        class User(BaseModel):
            id: int
            name: str
            email: str

        result = Result[User](
            request=request,
            response=response,
            data=User(id=1, name="John Doe", email="john@example.com"),
            metrics=metrics
        )
        ```

        Creating a Result with an error:
        ```python
        result = Result[User](
            request=request,
            error=HTTPError("Connection refused"),
            metrics=metrics
        )
        ```

        Using the Result in client code:
        ```python
        result = await client.get("https://api.example.com/users/1", model=User)

        if result.error:
            print(f"Error: {result.error}")
        else:
            user = result.data  # Typed as User
            print(f"User: {user.name}, Email: {user.email}")
            print(f"Request took {result.metrics.total_duration_ms:.2f}ms")
        ```
    """

    request: Request = Field(..., description="The original request that was sent")
    response: Optional[Response] = Field(
        default=None, description="The HTTP response received (if successful)"
    )
    data: Optional[T] = Field(
        default=None,
        description="Parsed response data as a Pydantic model (if successful and model provided)",
    )
    error: Optional[BaseException] = Field(
        default=None,
        description="Exception that occurred during processing (if failed)",
    )
    metrics: RequestMetrics = Field(
        ..., description="Performance metrics collected during the request"
    )

    model_config = {"arbitrary_types_allowed": True}

    @field_validator("data")
    @classmethod
    def validate_data_with_error(cls, value: Optional[T], info):
        """Validate that data and error are not both present.

        Args:
            value: The data value to validate
            info: Validation context

        Returns:
            The validated data value

        Raises:
            ValueError: If both data and error are present
        """
        error = info.data.get("error")
        if value is not None and error is not None:
            raise ValueError("Cannot have both data and error in a Result")
        return value

    @property
    def is_success(self) -> bool:
        """Check if the request was successful.

        A request is considered successful if there is no error and either:
        1. There is a response with a successful status code, or
        2. There is parsed data available

        Returns:
            True if the request was successful, False otherwise
        """
        return self.error is None and (
            (self.response is not None and self.response.is_success)
            or self.data is not None
        )

    @property
    def is_error(self) -> bool:
        """Check if the request resulted in an error.

        Returns:
            True if there is an error, False otherwise
        """
        return self.error is not None

    @property
    def status_code(self) -> Optional[int]:
        """Get the HTTP status code if a response was received.

        Returns:
            The status code or None if no response was received
        """
        return self.response.status_code if self.response else None

    @property
    def elapsed_ms(self) -> Optional[float]:
        """Get the total request duration in milliseconds.

        Returns:
            Total duration in milliseconds or None if not yet completed
        """
        return self.metrics.total_duration_ms if self.metrics else None

    @property
    def redirect_count(self) -> int:
        """Get the number of redirects that occurred during the request.

        Returns:
            Number of redirects
        """
        return self.metrics.redirect_count if self.metrics else 0

    @property
    def retry_count(self) -> int:
        """Get the number of retry attempts made during the request.

        Returns:
            Number of retry attempts
        """
        return self.metrics.retry_attempts if self.metrics else 0
