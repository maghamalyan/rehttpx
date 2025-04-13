# ReHTTPX

<div align="center">

[![Python Version](https://img.shields.io/badge/python-3.10%2B-blue.svg)](https://www.python.org/downloads/)
[![License](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)

</div>

A modern, async-first HTTP client library built on [httpx](https://www.python-httpx.org/) with middleware architecture, resilience features, and comprehensive error handling.

## Features

- 🚀 **Modern Async Foundation**: Built on httpx with full async/await support
- 🧩 **Middleware Architecture**: Flexible request/response processing pipeline
- 🔄 **Retries**: Configurable retry behavior with backoff and jitter
- 🔒 **Circuit Breaking**: Prevent cascading failures when services are down
- 📦 **Caching**: Efficient response caching with multiple backends (Memory, Redis)
- ⏱ **Rate Limiting**: Client-side throttling to respect API rate limits
- 📊 **Metrics Collection**: Built-in metrics for monitoring and troubleshooting
- 🛡 **Type Safety**: Fully typed with Pydantic models for configuration and responses
- 🧠 **Smart Error Handling**: Rich error context and structured exceptions

## Installation

```bash
# Core installation
pip install rehttpx

# With Redis cache support
pip install rehttpx[redis]

# Development installation
pip install rehttpx[dev]

# Documentation tools
pip install rehttpx[docs]
```

## Quick Start

### Basic Usage

```python
import asyncio
from rehttpx import AsyncHTTPClient, ClientConfig
from pydantic import BaseModel


class Todo(BaseModel):
    id: int
    title: str
    completed: bool
    userId: int


async def fetch_todo(todo_id: int):
    # Create client config with base URL
    config = ClientConfig(base_url="https://jsonplaceholder.typicode.com")

    # Use client with context manager for proper resource cleanup
    async with AsyncHTTPClient(config) as client:
        # Make request with automatic model parsing
        result = await client.get(f"/todos/{todo_id}", response_model=Todo)

        # Handle result
        if result.error:
            print(f"Error: {result.error}")
            return None

        todo = result.data
        print(f"Todo #{todo.id}: {todo.title}")
        print(f"Completed: {todo.completed}")
        print(f"Request took: {result.metrics.total_duration_ms:.2f}ms")

        return todo


# Run the example
asyncio.run(fetch_todo(1))
```

### Request with Resilience Features

```python
from rehttpx import AsyncHTTPClient, ClientConfig
from rehttpx.config import RetryConfig, CacheConfig, CircuitBreakerConfig
from pydantic import BaseModel, HttpUrl, SecretStr
from rehttpx.auth import BearerAuth


class WeatherResponse(BaseModel):
    location: str
    temperature: float
    feels_like: float
    humidity: int
    wind_speed: float
    conditions: str


async def get_weather(city: str, api_key: str):
    # Configure the client with resilience features
    config = ClientConfig(
        base_url="https://api.weather.example.com",
        # Authentication
        auth=BearerAuth(token=SecretStr(api_key)),

        # Retry logic for transient failures
        retry=RetryConfig(
            max_retries=3,
            retry_statuses=[429, 500, 502, 503, 504],
            backoff_factor=0.5,
            jitter_ratio=0.1,
        ),

        # Response caching for performance
        cache=CacheConfig(
            enabled=True,
            default_ttl=300,  # Cache responses for 5 minutes
            backend={"backend_type": "memory", "max_size": 100},
        ),

        # Circuit breaker to prevent cascading failures
        circuit_breaker=CircuitBreakerConfig(
            enabled=True,
            failure_threshold=5,
            recovery_timeout=30.0,
        ),
    )

    async with AsyncHTTPClient(config) as client:
        # Query params are passed as a dictionary
        result = await client.get(
            "/current",
            params={"city": city},
            response_model=WeatherResponse
        )

        if result.error:
            print(f"Failed to get weather: {result.error}")
            return None

        weather = result.data
        print(f"Weather in {weather.location}: {weather.conditions}")
        print(f"Temperature: {weather.temperature}°C (feels like {weather.feels_like}°C)")
        print(f"Humidity: {weather.humidity}%")
        print(f"Wind speed: {weather.wind_speed} m/s")

        # Access cache hit information from metrics
        if result.metrics.was_cached:
            print("Results from cache")

        return weather
```

## Key Components

### Client Configuration

Configure the client with various options using Pydantic models:

```python
from rehttpx import ClientConfig
from rehttpx.config import (
    RetryConfig, RateLimitConfig, CacheConfig,
    CircuitBreakerConfig, TimeoutConfig, TLSConfig
)
from rehttpx.auth import BasicAuth, BearerAuth
from pydantic import HttpUrl, SecretStr

config = ClientConfig(
    base_url=HttpUrl("https://api.example.com"),

    # Default timeout settings for all requests (can be overridden per-request)
    timeout=TimeoutConfig(
        connect=5.0,    # Connection timeout
        read=15.0,      # Read timeout
        write=15.0,     # Write timeout
        pool=5.0        # Pool timeout
    ),

    # Authentication (Basic or Bearer shown)
    # auth=BasicAuth(username="user", password=SecretStr("pass")),
    auth=BearerAuth(token=SecretStr("your-api-token")),

    # Automatic retries on specific errors/statuses
    retry=RetryConfig(
        max_retries=3,
        retry_statuses=[429, 500, 502, 503, 504],
        backoff_factor=0.5,
        jitter_ratio=0.1,
        retry_on_timeout=True # Retry on timeouts as well
    ),

    # Client-side rate limiting
    rate_limit=RateLimitConfig(
        calls_per_second=10,
        max_burst=20,          # Allow bursts up to 20 requests
        scope="host",          # Limit per target host (or "client")
        raise_on_limit=False   # Wait if limit hit (or True to raise RateLimitError)
    ),

    # Response Caching (in-memory example)
    cache=CacheConfig(
        enabled=True,
        default_ttl=300,       # Cache responses for 5 minutes by default
        backend={"backend_type": "memory", "max_size": 100} # Or use RedisCacheOptions
    ),

    # Circuit Breaker
    circuit_breaker=CircuitBreakerConfig(
        enabled=True,
        failure_threshold=5,   # Open after 5 consecutive failures
        recovery_timeout=30.0, # Attempt recovery after 30s
        # expected_exception_filter=lambda e: isinstance(e, (NotFoundError)) # Don't count specific errors as failures
    ),

    # TLS Configuration
    tls=TLSConfig(
        verify=True, # Set to False to disable SSL verification (not recommended)
        # cert=('/path/to/client.crt', '/path/to/client.key')
    )
)
```

### Error Handling

ReHTTPX provides two approaches to error handling:

#### Exception-based (Default)

By default (`raise_for_status=True` in `ClientConfig`), the client raises exceptions derived from `HTTPError` for failed requests. You can catch the base `HTTPError` or specific subclasses for granular control.

```python
from rehttpx import AsyncHTTPClient, ClientConfig
from rehttpx.errors import (
    HTTPError, NotFoundError, ServerError, RateLimitError, ValidationError,
    RequestTimeoutError, ConnectTimeoutError, CircuitBreakerOpenError
)

async def example():
    config = ClientConfig(base_url="https://api.example.com")

    async with AsyncHTTPClient(config) as client:
        try:
            result = await client.get("/users/123")
            # Process successful response
        except NotFoundError as e:
            print(f"User not found: {e.request.url}")
        except RequestTimeoutError as e:
            print(f"Request timed out: {e.message}")
        except RateLimitError as e:
            print(f"Rate limit hit. Wait for {e.wait_time:.2f}s. Bucket: {e.bucket_name}")
        except CircuitBreakerOpenError as e:
            print(f"Circuit breaker is open. Failing fast. Wait {e.retry_after:.2f}s.")
        except ServerError as e:
            print(f"Server error {e.status_code} for {e.request.url}")
        except ValidationError as e:
            print(f"Response validation failed: {e}")
        except HTTPError as e:
            # Catch any other HTTP-related errors
            print(f"An HTTP error occurred: {e}")
        except Exception as e:
            # Catch non-HTTP errors
            print(f"An unexpected error occurred: {e}")
```

Key specific exceptions include:
*   `TimeoutError` subclasses (`ConnectTimeoutError`, `ReadTimeoutError`, `WriteTimeoutError`, `PoolTimeoutError`, `RequestTimeoutError`)
*   `NetworkError` subclasses (`ConnectError`, etc.)
*   HTTP Status Code errors (`ClientError`, `ServerError`, and specific ones like `BadRequestError`, `NotFoundError`, `InternalServerError`)
*   Middleware errors (`RateLimitError`, `CircuitBreakerOpenError`)
*   Validation errors (`ValidationError`)

#### Result Object (`raise_for_status=False`)

Set `raise_for_status=False` in `ClientConfig` to prevent exceptions. Instead, check the `result.error` attribute.

```python
from rehttpx import AsyncHTTPClient, ClientConfig

async def example():
    config = ClientConfig(
        base_url="https://api.example.com",
        raise_for_status=False  # Don't raise exceptions
    )

    async with AsyncHTTPClient(config) as client:
        result = await client.get("/users/123")

        if result.error:
            error_type = type(result.error).__name__
            print(f"Error occurred: {error_type} - {result.error}")
            return

        # Process successful response
        user = result.response.json()
        print(f"User: {user['name']}")
```

### Middleware Architecture

ReHTTPX uses a middleware pipeline for request/response processing:

```python
from rehttpx import AsyncHTTPClient, ClientConfig
from rehttpx.middleware import Middleware
from rehttpx.models import RequestContext
import time

class TimingMiddleware(Middleware):
    """Custom middleware to track request timing"""

    async def process_request(self, context: RequestContext) -> RequestContext:
        context.custom_data["start_time"] = time.monotonic()
        print(f"Starting request to: {context.request.url}")
        return context

    async def process_response(self, context: RequestContext) -> RequestContext:
        start_time = context.custom_data.get("start_time", 0)
        duration = time.monotonic() - start_time
        print(f"Request completed in {duration:.3f}s")
        return context

# Use in client
client = AsyncHTTPClient(
    config=ClientConfig(base_url="https://api.example.com"),
    override_middlewares=[TimingMiddleware(), ...],  # Replace default middleware
)
```

## Metrics Collection

ReHTTPX automatically collects various metrics related to request performance and resilience features, allowing you to monitor API interactions effectively. You can use built-in exporters or create your own.

Key metrics include:
*   Request timing (total duration, connection time, etc.)
*   Success/failure counts and rates
*   Retry attempts
*   Cache hits/misses
*   Rate limit events (throttled requests)
*   Circuit breaker state changes (opened, closed, half-open)

Track API performance and reliability:

```python
from rehttpx import AsyncHTTPClient, ClientConfig
from rehttpx.metrics import DictionaryExporter

async def example():
    config = ClientConfig(base_url="https://api.example.com")

    # Create metrics exporter
    exporter = DictionaryExporter()

    async with AsyncHTTPClient(config, metrics_exporter=exporter) as client:
        # Make some requests
        await client.get("/api/endpoint1")
        await client.get("/api/endpoint2")

        # Export and analyze metrics
        metrics = await exporter.get_metrics()

        print(f"Total requests: {metrics['total_requests']}")
        print(f"Successful requests: {metrics['successful_requests']}")
        print(f"Success rate: {metrics['success_rate']:.2%}")
        print(f"Average response time: {metrics['durations'].get('avg_ms', 0):.2f}ms")

        # Middleware metrics
        middleware_metrics = metrics['middleware']
        print(f"Cache hits: {middleware_metrics.get('cache_hits', 0)}")
        print(f"Retry attempts: {middleware_metrics.get('retry_attempts', 0)}")
```

## Advanced Features

### Redis Caching

For distributed environments, use Redis for caching:

```python
from rehttpx import AsyncHTTPClient, ClientConfig
from rehttpx.config import CacheConfig, RedisCacheOptions

# Configure Redis cache
config = ClientConfig(
    base_url="https://api.example.com",
    cache=CacheConfig(
        enabled=True,
        default_ttl=300,  # 5 minutes
        backend=RedisCacheOptions(
            host="localhost",
            port=6379,
            password="optional_password",
            db=0,
            key_prefix="myapp:",
            socket_timeout=2.0,
        ),
    ),
)

client = AsyncHTTPClient(config)
```

### HTTP Methods

The client supports all standard HTTP methods with consistent interfaces:

```python
# GET request
result = await client.get("/users")

# POST request with JSON data
user = {"name": "John", "email": "john@example.com"}
result = await client.post("/users", json=user)

# POST with form data
result = await client.post("/upload", data={"name": "file1"}, files={"file": open("image.png", "rb")})

# PUT request
result = await client.put("/users/123", json={"name": "Updated Name"})

# PATCH request
result = await client.patch("/users/123", json={"status": "active"})

# DELETE request
result = await client.delete("/users/123")

# HEAD request
result = await client.head("/status")

# OPTIONS request
result = await client.options("/users")
```

### Request Context

Access and manipulate the request context to pass data between middleware:

```python
from rehttpx import AsyncHTTPClient, ClientConfig
from rehttpx.middleware import Middleware
from rehttpx.models import RequestContext
import uuid

class TracingMiddleware(Middleware):
    async def process_request(self, context: RequestContext) -> RequestContext:
        # Add tracing headers to the request
        trace_id = str(uuid.uuid4())
        context.request.headers["X-Trace-ID"] = trace_id

        # Store in custom data for other middleware to access
        context.custom_data["trace_id"] = trace_id
        return context

    async def process_response(self, context: RequestContext) -> RequestContext:
        # Log with trace ID
        trace_id = context.custom_data.get("trace_id", "unknown")
        print(f"[{trace_id}] Response received: {context.response.status_code}")
        return context
```

## Documentation

Comprehensive documentation is available at [docs.rehttpx.io](https://docs.rehttpx.io).

## Development

### Setup Development Environment

```bash
# Clone the repository
git clone https://github.com/mishaaghamalyan/rehttpx.git
cd rehttpx

# Create and activate virtual environment
python -m venv venv
source venv/bin/activate  # On Windows: venv\Scripts\activate

# Install development dependencies
pip install -e ".[dev,docs]"
```

### Run Tests

```bash
# Run all tests
pytest

# Run specific test file
pytest tests/rehttpx/test_client.py

# Run with coverage
pytest --cov=rehttpx tests/
```

### Build Documentation

```bash
# Build and serve documentation locally
mkdocs serve
```

## Contributing

Contributions are welcome! Please feel free to submit a pull request.

1. Fork the repository
2. Create your feature branch (`git checkout -b feature/amazing-feature`)
3. Commit your changes (`git commit -m 'Add some amazing feature'`)
4. Push to the branch (`git push origin feature/amazing-feature`)
5. Open a Pull Request

Please make sure your code passes all tests and linting checks.

## License

ReHTTPX is licensed under the MIT License. See the [LICENSE](LICENSE) file for details.
