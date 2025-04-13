"""
Configuration module for rehttpx client and middleware components.

This module defines the configuration models for all rehttpx components, using Pydantic
for validation and type safety. The main ClientConfig class composes all sub-configurations
and serves as the primary configuration entry point for the AsyncHTTPClient.

Each middleware component has its own configuration class with sensible defaults, and
the configuration classes provide field validation to ensure correctness. The module
also defines configuration for different cache backends and other components.
"""

from typing import Callable, Dict, List, Literal, Optional, Type, Union, Any, Tuple

import httpx
from pydantic import (
    BaseModel,
    Field,
    HttpUrl,
    SecretStr,
    field_validator,
    ValidationError,
)


class TimeoutConfig(BaseModel):
    """
    Configuration for request timeouts with granular control.

    This class allows you to configure timeouts for different stages of the request
    lifecycle to ensure proper resource management and responsiveness.

    Attributes:
        connect: Timeout for establishing a connection to the server (in seconds)
        read: Timeout for receiving data from the server (in seconds)
        write: Timeout for sending data to the server (in seconds)
        pool: Timeout for acquiring a connection from the pool (in seconds)
        total: Optional total timeout for the entire request (in seconds)
        default_per_attempt: When using retry middleware, timeout per individual attempt
            If not set, the regular timeouts are used for each attempt

    Examples:
        Basic timeout configuration with default values:
        ```python
        timeout_config = TimeoutConfig()
        ```

        Custom timeout configuration for slow servers:
        ```python
        timeout_config = TimeoutConfig(
            connect=10.0,  # Allow more time to establish connection
            read=60.0,     # Allow more time to read data from slow server
            write=30.0,    # Standard write timeout
            total=120.0    # Cap total request time at 2 minutes
        )
        ```

        Timeout configuration with per-attempt settings for retry middleware:
        ```python
        timeout_config = TimeoutConfig(
            connect=5.0,
            read=30.0,
            total=60.0,
            default_per_attempt=15.0  # Each retry attempt gets 15 seconds
        )
        ```
    """

    connect: float = Field(
        default=5.0,
        ge=0.1,
        description="Timeout for establishing a connection to the server (in seconds)",
        title="Connection Timeout",
        examples=[5.0, 10.0, 30.0],
        json_schema_extra={
            "minimum": 0.1,
            "recommended_range": [3.0, 15.0],
            "notes": "Values below 1.0 may be too aggressive for most networks. For high-latency networks, consider values around 10-15 seconds.",
        },
    )
    read: float = Field(
        default=30.0,
        ge=0.1,
        description="Timeout for receiving data from the server (in seconds)",
        title="Read Timeout",
        examples=[30.0, 60.0, 120.0],
        json_schema_extra={
            "minimum": 0.1,
            "recommended_range": [15.0, 60.0],
            "notes": "Should be proportional to the expected response size. For APIs that return large payloads, consider increasing this value.",
        },
    )
    write: float = Field(
        default=30.0,
        ge=0.1,
        description="Timeout for sending data to the server (in seconds)",
        title="Write Timeout",
        examples=[30.0, 60.0],
        json_schema_extra={
            "minimum": 0.1,
            "recommended_range": [15.0, 60.0],
            "notes": "Should be proportional to the request payload size. For file uploads, consider increasing this value.",
        },
    )
    pool: float = Field(
        default=5.0,
        ge=0.1,
        description="Timeout for acquiring a connection from the pool (in seconds)",
        title="Pool Timeout",
        examples=[5.0, 10.0],
        json_schema_extra={
            "minimum": 0.1,
            "recommended_range": [3.0, 10.0],
            "notes": "If this times out frequently, consider increasing the pool size or investigating connection leaks.",
        },
    )
    total: Optional[float] = Field(
        default=60.0,
        ge=0.1,
        description="Total timeout for the entire request (in seconds)",
        title="Total Timeout",
        examples=[60.0, 120.0, 300.0],
        json_schema_extra={
            "minimum": 0.1,
            "recommended_range": [30.0, 300.0],
            "notes": "Controls the maximum duration for the entire request. Should be greater than the sum of connect and read timeouts.",
        },
    )
    default_per_attempt: Optional[float] = Field(
        default=None,
        ge=0.1,
        description="When using retry middleware, timeout per individual attempt (in seconds)",
        title="Per-Attempt Timeout",
        examples=[15.0, 30.0],
        json_schema_extra={
            "minimum": 0.1,
            "recommended_range": [5.0, 30.0],
            "notes": "Should be lower than the standard timeouts to prevent the total time from becoming too large when retrying.",
        },
    )

    @field_validator("total")
    @classmethod
    def validate_total_timeout(cls, v, info):
        """Validate that total timeout is sensible relative to other timeouts."""
        if v is not None:
            connect = info.data.get("connect", 5.0)
            read = info.data.get("read", 30.0)

            # Total timeout should be at least as large as connect + read
            min_recommended = connect + read
            if v < min_recommended:
                # This is a warning, not an error
                # Safely handle context being None during direct instantiation
                if info.context:
                    warnings = info.context.setdefault("warnings", [])
                    warnings.append(
                        f"Total timeout ({v}s) is less than connect ({connect}s) + read ({read}s) = {min_recommended}s, "
                        f"which might cause premature timeouts."
                    )
                else:
                    # Log a warning if context is unavailable (e.g., direct instantiation)
                    import logging

                    logging.warning(
                        f"Total timeout ({v}s) is less than connect ({connect}s) + read ({read}s) = {min_recommended}s, "
                        f"which might cause premature timeouts. (Validation context not available)"
                    )

        return v


class RetryConfig(BaseModel):
    """
    Configuration for request retry behavior.

    This class configures the retry middleware which automatically retries failed
    HTTP requests based on configurable policies. It's designed to handle transient
    failures like network issues, server errors, and rate limiting with intelligent
    retry logic.

    Attributes:
        max_retries: Maximum number of retry attempts (0 disables retries)
        retry_statuses: HTTP status codes that should trigger a retry
        retry_methods: HTTP methods that are safe to retry
        retry_exceptions: Exception types that should trigger a retry
        backoff_factor: Base delay factor for exponential backoff (in seconds)
        max_backoff: Maximum delay for exponential backoff (in seconds)
        jitter_ratio: Maximum random fractional jitter to add to backoff
        respect_retry_after_header: Whether to respect Retry-After headers
        use_per_attempt_timeout: Whether to use different timeouts for retried attempts
        per_attempt_timeout_factor: Factor to multiply the timeout by for each retry attempt
            (e.g., 0.8 means each retry gets 80% of the original timeout)

    Examples:
        Basic retry configuration with default values:
        ```python
        retry_config = RetryConfig()  # 3 retries with default settings
        ```

        Disable retries:
        ```python
        retry_config = RetryConfig(max_retries=0)
        ```

        Custom retry configuration for aggressive retrying:
        ```python
        from rehttpx.errors import HttpConnectionError, RequestTimeoutError

        retry_config = RetryConfig(
            max_retries=5,                              # Try up to 5 times
            retry_statuses=[429, 500, 502, 503, 504],   # Server errors and rate limits
            retry_methods=["GET", "HEAD", "OPTIONS"],   # Only retry idempotent methods
            retry_exceptions=[                          # Network-related exceptions
                HttpConnectionError,
                RequestTimeoutError
            ],
            backoff_factor=0.5,                         # Start with 0.5s delays, then exponential
            max_backoff=60.0,                           # Cap backoff at 60 seconds
            jitter_ratio=0.2                            # Add up to 20% random jitter
        )
        ```

        Configuration with custom timeouts for retries:
        ```python
        retry_config = RetryConfig(
            max_retries=3,
            use_per_attempt_timeout=True,               # Use shorter timeouts for retries
            per_attempt_timeout_factor=0.6              # Each retry gets 60% of original timeout
        )
        ```
    """

    max_retries: int = Field(
        default=3,
        ge=0,
        description="Maximum number of retry attempts",
        title="Maximum Retries",
        examples=[3, 5, 0],
        json_schema_extra={
            "minimum": 0,
            "recommended_range": [1, 5],
            "notes": "Set to 0 to disable retries. Values above 5 are rarely useful and may overload servers.",
        },
    )
    retry_statuses: List[int] = Field(
        default_factory=lambda: [429, 500, 502, 503, 504],
        description="HTTP status codes that should trigger a retry",
        title="Retry Status Codes",
        examples=[[429, 500, 502, 503, 504], [500, 502, 503]],
        json_schema_extra={
            "valid_values": list(range(400, 600)),  # All 4xx and 5xx codes
            "recommended_values": [429, 500, 502, 503, 504],
            "notes": "429 indicates rate limiting, 5xx codes indicate server errors. Typically don't retry 4xx except 429.",
        },
    )
    retry_methods: List[str] = Field(
        default_factory=lambda: ["GET", "HEAD", "OPTIONS"],
        description="HTTP methods that are safe to retry",
        title="Retry Methods",
        examples=[
            ["GET", "HEAD", "OPTIONS"],
            ["GET", "HEAD", "OPTIONS", "DELETE", "PUT"],
        ],
        json_schema_extra={
            "valid_values": [
                "GET",
                "HEAD",
                "OPTIONS",
                "DELETE",
                "PUT",
                "POST",
                "PATCH",
            ],
            "recommended_values": ["GET", "HEAD", "OPTIONS"],
            "notes": "Only retry idempotent methods by default. DELETE/PUT/POST/PATCH may cause side effects if retried.",
        },
    )
    retry_exceptions: List[Type[Exception]] = Field(
        default_factory=lambda: [],  # Will be populated with HttpConnectionError, RequestTimeoutError in client.py
        description="Exception types that should trigger a retry",
        title="Retry Exceptions",
        json_schema_extra={
            "notes": "Common network-related exceptions are added by default, but can be customized here."
        },
    )
    backoff_factor: float = Field(
        default=0.3,
        ge=0,
        description="Base delay factor for exponential backoff",
        title="Backoff Factor",
        examples=[0.3, 0.5, 1.0],
        json_schema_extra={
            "minimum": 0,
            "recommended_range": [0.1, 1.0],
            "notes": "Delay formula: {backoff_factor} * (2 ** {retry_number}). Higher values mean longer waits between retries.",
        },
    )
    max_backoff: float = Field(
        default=60.0,
        ge=0,
        description="Maximum delay for exponential backoff",
        title="Maximum Backoff",
        examples=[30.0, 60.0, 120.0],
        json_schema_extra={
            "minimum": 0,
            "recommended_range": [30.0, 120.0],
            "notes": "Caps exponential backoff to prevent excessively long delays.",
        },
    )
    jitter_ratio: float = Field(
        default=0.1,
        ge=0,
        le=1.0,
        description="Maximum random fractional jitter",
        title="Jitter Ratio",
        examples=[0.1, 0.2, 0.5],
        json_schema_extra={
            "minimum": 0,
            "maximum": 1.0,
            "recommended_range": [0.1, 0.3],
            "notes": "Adds randomness to backoff to prevent request thundering herd. 0.1 means ±10% variation.",
        },
    )
    respect_retry_after_header: bool = Field(
        default=True,
        description="Whether to respect Retry-After headers",
        title="Respect Retry-After",
        examples=[True, False],
        json_schema_extra={
            "notes": "When True, the retry delay will be taken from the Retry-After header if present."
        },
    )
    use_per_attempt_timeout: bool = Field(
        default=True,
        description="Whether to use different timeouts for retried attempts",
        title="Use Per-Attempt Timeout",
        examples=[True, False],
        json_schema_extra={
            "notes": "When True, retries will use a shorter timeout calculated from per_attempt_timeout_factor."
        },
    )
    per_attempt_timeout_factor: float = Field(
        default=0.8,
        gt=0,
        le=1.0,
        description="Factor to multiply the timeout by for each retry attempt",
        title="Per-Attempt Timeout Factor",
        examples=[0.8, 0.5],
        json_schema_extra={
            "minimum": 0.1,  # Practical minimum
            "maximum": 1.0,
            "recommended_range": [0.5, 0.9],
            "notes": "Only used when use_per_attempt_timeout=True. 0.8 means retry with 80% of the original timeout.",
        },
    )

    @field_validator("retry_statuses")
    @classmethod
    def validate_retry_statuses(cls, v):
        """Validate retry status codes."""
        if not v:
            return v

        # Ensure status codes are valid HTTP status codes
        for status in v:
            if status < 100 or status > 599:
                raise ValueError(
                    f"Invalid HTTP status code: {status}. Must be between 100-599."
                )

        # Warn about retrying 4xx that aren't 429
        client_errors = [s for s in v if 400 <= s < 500 and s != 429]
        if client_errors:
            codes_str = ", ".join(map(str, client_errors))
            # This is a warning, not an error
            # In real usage, we'd add this to a warnings collection
            # Here, we're logging the warning since we don't have a context object
            import logging

            logging.warning(
                f"Retrying client error status codes ({codes_str}) may not be effective "
                f"as these typically indicate client-side issues, not server problems."
            )

        return v

    @field_validator("retry_methods")
    @classmethod
    def validate_retry_methods(cls, v):
        """Validate retry methods."""
        if not v:
            return v

        # Standardize method names to uppercase
        v = [method.upper() for method in v]

        # Valid HTTP methods
        valid_methods = [
            "GET",
            "HEAD",
            "POST",
            "PUT",
            "DELETE",
            "CONNECT",
            "OPTIONS",
            "TRACE",
            "PATCH",
        ]
        for method in v:
            if method not in valid_methods:
                raise ValueError(
                    f"Invalid HTTP method: {method}. Must be one of {', '.join(valid_methods)}."
                )

        # Warn about retrying non-idempotent methods
        non_idempotent = [m for m in v if m in ["POST", "PATCH"]]
        if non_idempotent:
            methods_str = ", ".join(non_idempotent)
            import logging

            logging.warning(
                f"Retrying non-idempotent methods ({methods_str}) may cause unintended side effects. "
                f"Only retry these methods if you're certain your API endpoints can handle it safely."
            )

        return v


class RedisCacheOptions(BaseModel):
    """
    Configuration options for Redis cache backend.

    This class defines all the parameters needed to configure a Redis cache backend,
    including connection settings, pool configuration, and cache-specific options.

    Attributes:
        backend_type: Identifies this as a Redis backend (used for discrimination)
        host: Redis server hostname or IP address
        port: Redis server port
        db: Redis database number to use
        password: Optional password for Redis authentication
        key_prefix: Prefix added to all cache keys to avoid collisions
        connection_timeout: Timeout for connecting to Redis
        socket_keepalive: Whether to use socket keepalive
        default_ttl: Default time-to-live for cached items
        use_connection_pool: Whether to use a connection pool
        max_connections: Maximum number of connections in the pool
        min_connections: Minimum number of connections to maintain in the pool
        max_connection_age: Maximum age of connections before recycling
        retry_on_timeout: Whether to retry operations when a timeout occurs
        reconnect_attempts: Maximum number of reconnection attempts
        reconnect_delay: Delay between reconnection attempts in seconds

    Examples:
        Basic Redis cache configuration with local server:
        ```python
        redis_config = RedisCacheOptions()  # Local Redis on default port
        ```

        Connecting to a remote Redis server with authentication:
        ```python
        from pydantic import SecretStr

        redis_config = RedisCacheOptions(
            host="redis.example.com",
            port=6379,
            db=2,                             # Use database 2
            password=SecretStr("password123"),
            key_prefix="api_client:",         # Custom key prefix
            default_ttl=600                   # 10-minute cache TTL
        )
        ```

        Advanced Redis configuration with connection pooling:
        ```python
        redis_config = RedisCacheOptions(
            host="redis.example.com",
            port=6379,
            use_connection_pool=True,
            max_connections=20,               # Allow up to 20 connections
            min_connections=2,                # Keep at least 2 connections ready
            max_connection_age=300,           # Recycle connections after 5 minutes
            connection_timeout=3.0,           # 3-second connection timeout
            reconnect_attempts=5,             # Try 5 times to reconnect
            reconnect_delay=2.0,              # Wait 2 seconds between attempts
            retry_on_timeout=True             # Retry operations that timeout
        )
        ```
    """

    backend_type: Literal["redis"] = "redis"
    host: str = Field(
        default="localhost",
        description="Redis server host",
        title="Redis Host",
        examples=["localhost", "redis.example.com", "10.0.0.1"],
        json_schema_extra={
            "recommended_values": ["localhost"],
            "notes": "Hostname or IP address of the Redis server. Use localhost for development, a specific hostname or IP for production.",
        },
    )
    port: int = Field(
        default=6379,
        description="Redis server port",
        title="Redis Port",
        examples=[6379, 6380],
        json_schema_extra={
            "minimum": 1,
            "maximum": 65535,
            "recommended_values": [6379],
            "notes": "The standard Redis port is 6379. Only change if your Redis instance uses a non-standard port.",
        },
    )
    db: int = Field(
        default=0,
        description="Redis database number",
        title="Redis Database",
        examples=[0, 1, 2],
        json_schema_extra={
            "minimum": 0,
            "maximum": 15,  # Default Redis config has 16 databases (0-15)
            "recommended_range": [0, 15],
            "notes": "Redis supports multiple logical databases (0-15 by default). Use different DBs to isolate data for different applications.",
        },
    )
    password: Optional[SecretStr] = Field(
        default=None,
        description="Redis password",
        title="Redis Password",
        json_schema_extra={
            "notes": "Required if Redis server has authentication enabled. Should be stored securely, not hardcoded."
        },
    )
    key_prefix: str = Field(
        default="rehttpx_cache:",
        description="Prefix for all cache keys",
        title="Key Prefix",
        examples=["rehttpx_cache:", "api_cache:", "app1:"],
        json_schema_extra={
            "notes": "Used to namespace keys and avoid collisions when sharing a Redis instance. Should be unique per application."
        },
    )
    connection_timeout: float = Field(
        default=2.0,
        description="Connection timeout in seconds",
        title="Connection Timeout",
        examples=[2.0, 5.0, 10.0],
        json_schema_extra={
            "minimum": 0.1,
            "recommended_range": [1.0, 10.0],
            "notes": "How long to wait when establishing a connection to Redis before giving up.",
        },
    )
    socket_keepalive: bool = Field(
        default=True,
        description="Whether to use socket keepalive",
        title="Socket Keepalive",
        examples=[True, False],
        json_schema_extra={
            "notes": "Keeps connections alive to prevent them from being closed by network devices. Recommended for production environments."
        },
    )
    default_ttl: int = Field(
        default=300,
        ge=0,
        description="Default time-to-live in seconds",
        title="Default TTL",
        examples=[300, 600, 3600],
        json_schema_extra={
            "minimum": 0,
            "recommended_range": [60, 3600],
            "notes": "How long items remain in cache by default. 0 means no expiration. Set based on how frequently your data changes.",
        },
    )

    # Connection pool settings
    use_connection_pool: bool = Field(
        default=True,
        description="Whether to use a connection pool",
        title="Use Connection Pool",
        examples=[True, False],
        json_schema_extra={
            "notes": "Pools reuse connections to improve performance. Almost always should be True except for very simple use cases."
        },
    )
    max_connections: int = Field(
        default=10,
        ge=1,
        description="Maximum number of connections in the pool",
        title="Max Connections",
        examples=[10, 20, 50],
        json_schema_extra={
            "minimum": 1,
            "recommended_range": [5, 50],
            "notes": "Higher values allow more concurrent Redis operations but consume more resources. Scale with your application concurrency.",
        },
    )
    min_connections: int = Field(
        default=1,
        ge=0,
        description="Minimum number of connections to maintain in the pool",
        title="Min Connections",
        examples=[1, 5],
        json_schema_extra={
            "minimum": 0,
            "recommended_range": [1, 10],
            "notes": "Pre-establishes connections for better initial performance. Should be less than max_connections.",
        },
    )
    max_connection_age: Optional[int] = Field(
        default=None,
        description="Maximum age of connections before recycling (in seconds)",
        title="Max Connection Age",
        examples=[600, 1800, 3600],
        json_schema_extra={
            "minimum": 60,  # Practical minimum
            "recommended_range": [600, 3600],
            "notes": "Recycles connections periodically to prevent issues with stale connections. None means no recycling.",
        },
    )

    # Reconnection settings
    retry_on_timeout: bool = Field(
        default=True,
        description="Whether to retry operations when a timeout occurs",
        title="Retry On Timeout",
        examples=[True, False],
        json_schema_extra={
            "notes": "Automatically retry Redis operations that timeout. Recommended for better resilience."
        },
    )
    reconnect_attempts: int = Field(
        default=3,
        ge=0,
        description="Maximum number of reconnection attempts",
        title="Reconnect Attempts",
        examples=[3, 5, 10],
        json_schema_extra={
            "minimum": 0,
            "recommended_range": [2, 5],
            "notes": "How many times to try reconnecting before giving up. 0 means no retries.",
        },
    )
    reconnect_delay: float = Field(
        default=1.0,
        ge=0,
        description="Delay between reconnection attempts in seconds",
        title="Reconnect Delay",
        examples=[1.0, 2.0, 5.0],
        json_schema_extra={
            "minimum": 0,
            "recommended_range": [0.5, 5.0],
            "notes": "How long to wait between reconnection attempts. Higher values reduce server load during outages.",
        },
    )

    @field_validator("host")
    @classmethod
    def validate_host(cls, v):
        """Validate Redis host."""
        if not v:
            raise ValueError("Redis host cannot be empty")
        if v.startswith("redis://") or v.startswith("rediss://"):
            raise ValueError(
                "Host should be a hostname or IP address without protocol prefix. "
                "Found URL-style value with redis:// prefix."
            )
        return v

    @field_validator("key_prefix")
    @classmethod
    def validate_key_prefix(cls, v):
        """Validate key prefix."""
        if not v:
            return "rehttpx_cache:"  # Default if empty

        # Ensure the prefix ends with a delimiter
        common_delimiters = [":", "-", "_", "."]
        if not any(v.endswith(d) for d in common_delimiters):
            # Add a colon if no delimiter is present
            v = f"{v}:"

        return v

    @field_validator("max_connections", "min_connections")
    @classmethod
    def validate_connection_pool_settings(cls, v, info):
        """Validate connection pool settings."""
        # This runs for both fields, so we need to check which one we're validating
        field_name = info.field_name

        if field_name == "min_connections":
            max_conn = info.data.get("max_connections", 10)
            if v > max_conn:
                raise ValueError(
                    f"min_connections ({v}) cannot be greater than max_connections ({max_conn})"
                )

        return v


class MemoryCacheOptions(BaseModel):
    """
    Configuration options for in-memory cache backend.

    This class configures the in-memory cache backend, which stores responses in the
    application's memory. It's simpler than Redis but doesn't persist between restarts
    and isn't shared between multiple instances.

    Attributes:
        backend_type: Identifies this as a memory backend (used for discrimination)
        max_size: Maximum number of items to store in the cache
        default_ttl: Default time-to-live for cached items in seconds
        use_weak_references: Whether to use weak references to allow garbage collection

    Examples:
        Basic in-memory cache configuration:
        ```python
        memory_config = MemoryCacheOptions()  # Default 100 items, 5-minute TTL
        ```

        Large cache with extended TTL:
        ```python
        memory_config = MemoryCacheOptions(
            max_size=1000,      # Store up to 1000 responses
            default_ttl=3600    # Cache for 1 hour
        )
        ```

        Cache with weak references to prevent memory leaks:
        ```python
        memory_config = MemoryCacheOptions(
            max_size=500,
            default_ttl=300,
            use_weak_references=True  # Allow cached items to be garbage collected
        )
        ```
    """

    backend_type: Literal["memory"] = "memory"
    max_size: int = Field(
        default=100,
        ge=0,
        description="Maximum number of items to store",
        title="Maximum Cache Size",
        examples=[100, 500, 1000],
        json_schema_extra={
            "minimum": 0,
            "recommended_range": [50, 1000],
            "notes": "Controls memory usage. 0 means unlimited (not recommended). Size should be based on your application's memory constraints and cache hit/miss patterns.",
        },
    )
    default_ttl: int = Field(
        default=300,
        ge=0,
        description="Default time-to-live in seconds",
        title="Default TTL",
        examples=[300, 600, 3600],
        json_schema_extra={
            "minimum": 0,
            "recommended_range": [60, 3600],
            "notes": "How long items remain in cache by default. 0 means no expiration. Set based on how frequently your data changes.",
        },
    )
    use_weak_references: bool = Field(
        default=False,
        description="Whether to use weak references for cached values, allowing them to be garbage collected",
        title="Use Weak References",
        examples=[False, True],
        json_schema_extra={
            "notes": "When True, allows Python to reclaim memory if objects are only referenced in the cache. Useful for memory-sensitive applications, but may cause unexpected cache misses."
        },
    )

    @field_validator("max_size")
    @classmethod
    def validate_max_size(cls, v):
        """Validate max size."""
        if v == 0:
            import logging

            logging.warning(
                "Setting max_size=0 disables size limits on the memory cache. "
                "This may lead to unbounded memory growth and potential memory leaks. "
                "Consider setting a reasonable limit based on your application needs."
            )
        elif v < 50:
            import logging

            logging.info(
                f"Small max_size ({v}) may lead to high cache churn and poor hit rates. "
                "Consider increasing if your application makes frequent API calls."
            )
        elif v > 10000:
            import logging

            logging.warning(
                f"Very large max_size ({v}) may consume excessive memory. "
                "Ensure your application has sufficient memory available."
            )
        return v


CacheBackend = RedisCacheOptions | MemoryCacheOptions
CacheBackendType = Literal["redis", "memory"]


class CacheConfig(BaseModel):
    """
    Configuration for response caching.

    This class configures the caching middleware, which can store and retrieve HTTP responses
    to improve performance and reduce load on backend services. It supports different cache
    backends like in-memory and Redis.

    Attributes:
        enabled: Whether caching is enabled
        default_ttl: Default time-to-live for cached responses in seconds
        backend: The cache backend configuration (Redis or memory)
        excluded_paths: URL paths that should not be cached
        respect_cache_control_headers: Whether to respect Cache-Control headers
        key_builder: Optional custom function to generate cache keys
        use_compression: Whether to compress cached responses
        compression_level: Compression level (1-9, higher is more compression)
        cache_vary_headers: Whether to respect Vary headers for cache hits
        include_headers_in_key: Whether to include headers in the cache key
        cache_key_headers: List of specific headers to include in the cache key
        normalize_query_parameters: Whether to sort and normalize query parameters

    Examples:
        Basic cache configuration with in-memory backend:
        ```python
        cache_config = CacheConfig(
            enabled=True,
            backend=MemoryCacheOptions(max_size=500)
        )
        ```

        Redis cache configuration with compression:
        ```python
        cache_config = CacheConfig(
            enabled=True,
            default_ttl=600,  # 10 minutes default TTL
            backend=RedisCacheOptions(
                host="redis.example.com",
                port=6379
            ),
            excluded_paths=["/auth/*", "/users/*/private"],  # Don't cache these paths
            use_compression=True,  # Compress cached responses
            compression_level=6     # Medium compression level
        )
        ```

        Advanced cache key configuration:
        ```python
        cache_config = CacheConfig(
            enabled=True,
            backend=MemoryCacheOptions(),
            include_headers_in_key=True,  # Include headers in cache key
            cache_key_headers=["Accept", "Accept-Language"],  # Only these headers affect the key
            normalize_query_parameters=True  # Sort query parameters for consistent keys
        )
        ```

        Custom cache key generation:
        ```python
        def custom_key_builder(request) -> str:
            # Generate custom cache key based on request properties
            return f"{request.method}:{request.url}:{request.headers.get('x-api-version', 'v1')}"

        cache_config = CacheConfig(
            enabled=True,
            backend=MemoryCacheOptions(),
            key_builder=custom_key_builder,
            respect_cache_control_headers=False  # Ignore Cache-Control headers
        )
        ```
    """

    enabled: bool = Field(
        default=True,
        description="Whether caching is enabled",
        title="Enabled",
        examples=[True, False],
        json_schema_extra={
            "notes": "Master switch for the caching system. Set to False to completely disable caching."
        },
    )
    default_ttl: int = Field(
        default=300,
        ge=0,
        description="Default time-to-live in seconds",
        title="Default TTL",
        examples=[300, 600, 3600],
        json_schema_extra={
            "minimum": 0,
            "recommended_range": [60, 3600],
            "notes": "How long responses remain in cache by default. Overridden by Cache-Control headers if respect_cache_control_headers=True.",
        },
    )
    backend: Optional[CacheBackend] = Field(
        default=None,
        discriminator="backend_type",
        title="Cache Backend",
        description="Configuration for the cache storage backend",
        json_schema_extra={
            "notes": "If None, caching will be disabled even if enabled=True. Choose MemoryCacheOptions for simplicity or RedisCacheOptions for persistence and sharing."
        },
    )
    excluded_paths: List[str] = Field(
        default_factory=list,
        description="URL paths that should not be cached",
        title="Excluded Paths",
        examples=[["/auth/*", "/users/*/private", "/dynamic/**"]],
        json_schema_extra={
            "notes": "Glob patterns for paths that should never be cached. Typically includes authentication endpoints, user-specific data, and dynamic content."
        },
    )
    respect_cache_control_headers: bool = Field(
        default=True,
        description="Whether to respect Cache-Control headers",
        title="Respect Cache-Control",
        examples=[True, False],
        json_schema_extra={
            "notes": "When True, HTTP Cache-Control headers from the server take precedence over default_ttl. Set to False to ignore these headers."
        },
    )
    key_builder: Optional[Callable] = Field(
        default=None,
        description="Optional custom function to generate cache keys",
        title="Custom Key Builder",
        json_schema_extra={
            "notes": "Function that takes a Request object and returns a string cache key. Use to customize how cache keys are generated."
        },
    )
    use_compression: bool = Field(
        default=False,
        description="Whether to compress cached responses",
        title="Use Compression",
        examples=[False, True],
        json_schema_extra={
            "notes": "When True, cached responses are compressed using zlib to reduce memory/storage usage. Adds slight CPU overhead."
        },
    )
    compression_level: int = Field(
        default=6,
        ge=1,
        le=9,
        description="Compression level (1-9, higher is more compression but slower)",
        title="Compression Level",
        examples=[6, 1, 9],
        json_schema_extra={
            "minimum": 1,
            "maximum": 9,
            "recommended_range": [4, 7],
            "notes": "Controls the zlib compression level. 1 is fastest but least compression, 9 is slowest but best compression, 6 is a good balance.",
        },
    )
    compression_min_size: int = Field(
        default=1024,
        ge=0,
        description="Minimum response size in bytes to apply compression",
        title="Compression Minimum Size",
        examples=[1024, 4096],
        json_schema_extra={
            "minimum": 0,
            "recommended_range": [512, 4096],
            "notes": "Only responses larger than this size will be compressed. Compressing very small responses adds overhead without significant storage savings.",
        },
    )
    cache_vary_headers: bool = Field(
        default=True,
        description="Whether to respect Vary headers for cache hits",
        title="Cache Vary Headers",
        examples=[True, False],
        json_schema_extra={
            "notes": "When True, the Vary header in responses is used to determine cache hits. Set to False to ignore Vary headers (not RFC compliant but can increase cache hits)."
        },
    )
    respect_expires_header: bool = Field(
        default=True,
        description="Whether to respect Expires header for TTL calculation",
        title="Respect Expires Header",
        examples=[True, False],
        json_schema_extra={
            "notes": "When True, the Expires header is used to determine cache TTL if no Cache-Control directives are present. Set to False to always use default_ttl instead."
        },
    )
    cache_non_success_responses: bool = Field(
        default=False,
        description="Whether to cache non-success (non-2xx) responses",
        title="Cache Non-Success Responses",
        examples=[False, True],
        json_schema_extra={
            "notes": "When True, responses with status codes outside the 200-299 range may be cached if they have explicit freshness information. Use with caution as it can cache error responses."
        },
    )
    include_headers_in_key: bool = Field(
        default=False,
        description="Whether to include headers in the cache key",
        title="Include Headers In Key",
        examples=[False, True],
        json_schema_extra={
            "notes": "When True, request headers are included in the cache key, allowing different responses for different header values. Increases key specificity but reduces hit rate."
        },
    )
    cache_key_headers: Optional[List[str]] = Field(
        default=None,
        description="List of specific headers to include in the cache key",
        title="Cache Key Headers",
        examples=[["Accept", "Accept-Language", "User-Agent"]],
        json_schema_extra={
            "notes": "Only these headers will be included in the cache key when include_headers_in_key=True. If None, all headers are included."
        },
    )
    normalize_query_parameters: bool = Field(
        default=True,
        description="Whether to sort and normalize query parameters in the cache key",
        title="Normalize Query Parameters",
        examples=[True, False],
        json_schema_extra={
            "notes": "When True, query parameters are sorted to ensure consistent cache keys regardless of parameter order in the URL."
        },
    )
    include_scheme_authority_in_key: bool = Field(
        default=True,
        description="Whether to include scheme and authority (protocol and domain) in the cache key",
        title="Include Scheme Authority In Key",
        examples=[True, False],
        json_schema_extra={
            "notes": "When True, the full URL including protocol and domain is used in the cache key. When False, only the path and query are used, useful for APIs accessible via different domains that return the same data."
        },
    )

    @field_validator("backend")
    @classmethod
    def validate_backend(cls, v, info):
        """Validate cache backend configuration."""
        enabled = info.data.get("enabled", True)

        if enabled and v is None:
            import logging

            logging.warning(
                "Cache is enabled but no backend is configured. "
                "Caching will be disabled. Consider providing a backend configuration."
            )

        return v

    @field_validator("excluded_paths")
    @classmethod
    def validate_excluded_paths(cls, v):
        """Validate excluded paths patterns."""
        import re

        # Check for valid glob patterns
        for pattern in v:
            if pattern == "":
                continue

            # Check for common errors in glob patterns
            if pattern.startswith("/") and "**" in pattern:
                # Valid pattern with ** wildcard
                pass
            elif pattern.startswith("/") and "*" in pattern:
                # Valid pattern with * wildcard
                pass
            elif re.search(r"[a-zA-Z0-9]$", pattern) and not pattern.endswith("/"):
                # Path to directory should end with / for clarity
                import logging

                logging.info(
                    f"Path pattern '{pattern}' does not end with '/' or a wildcard. "
                    f"If this is intended to match a directory, consider adding a trailing '/' or '/*'."
                )

        return v

    @field_validator("cache_key_headers")
    @classmethod
    def validate_cache_key_headers(cls, v, info):
        """Validate cache key headers."""
        include_headers = info.data.get("include_headers_in_key", False)

        if v is not None and not include_headers:
            import logging

            logging.info(
                "cache_key_headers is specified but include_headers_in_key=False, "
                "so headers will not be included in the cache key. "
                "Set include_headers_in_key=True to use the specified headers for cache keys."
            )

        if v is not None:
            # Convert all headers to lowercase for case-insensitive matching
            return [h.lower() for h in v]

        return v

    @field_validator("compression_level")
    @classmethod
    def validate_compression_level(cls, v, info):
        """Validate compression level."""
        use_compression = info.data.get("use_compression", False)

        if not use_compression and v != 6:  # Check if it's not the default value
            import logging

            logging.info(
                f"compression_level={v} is specified but use_compression=False, "
                f"so compression will not be used. "
                f"Set use_compression=True to enable compression with this level."
            )

        return v


class RateLimitConfig(BaseModel):
    """
    Configuration for client-side rate limiting.

    This class configures the rate limit middleware, which helps prevent overwhelming
    backend services by limiting the number of requests sent in a given time period.
    Rate limiting can be applied per client instance or per host.

    Attributes:
        enabled: Whether rate limiting is enabled
        calls_per_second: Maximum number of requests per second
        max_burst: Maximum number of requests allowed in a burst
        scope: Whether to apply limits per client instance or per host
        raise_on_limit: Whether to raise an exception when rate limit is exceeded instead of waiting

    Examples:
        Basic rate limiting configuration:
        ```python
        rate_limit_config = RateLimitConfig()  # Default 10 req/s
        ```

        Strict rate limiting for API with low quotas:
        ```python
        rate_limit_config = RateLimitConfig(
            enabled=True,
            calls_per_second=2.0,   # Only 2 requests per second
            max_burst=5             # Allow occasional bursts up to 5 requests
        )
        ```

        Host-based rate limiting with immediate errors:
        ```python
        rate_limit_config = RateLimitConfig(
            calls_per_second=5.0,
            scope="host",           # Apply limits per host rather than globally
            raise_on_limit=True     # Raise an exception immediately rather than waiting
        )
        ```

        Disable rate limiting:
        ```python
        rate_limit_config = RateLimitConfig(enabled=False)
        ```
    """

    enabled: bool = Field(
        default=True,
        description="Whether rate limiting is enabled",
        title="Enabled",
        examples=[True, False],
        json_schema_extra={
            "notes": "Master switch for rate limiting. Set to False to disable all rate limiting."
        },
    )
    calls_per_second: float = Field(
        default=10.0,
        gt=0,
        description="Maximum calls per second",
        title="Calls Per Second",
        examples=[10.0, 5.0, 1.0, 0.5],
        json_schema_extra={
            "minimum": 0.1,  # Practical minimum
            "recommended_range": [0.5, 20.0],
            "notes": "Controls request rate. Values < 1 mean less than one call per second (e.g., 0.5 = one call every 2 seconds). Set based on API limits.",
        },
    )
    max_burst: int = Field(
        default=20,
        ge=1,
        description="Maximum burst size",
        title="Maximum Burst Size",
        examples=[20, 30, 50],
        json_schema_extra={
            "minimum": 1,
            "recommended_range": [5, 50],
            "notes": "Allows occasional bursts above the rate limit. Higher values allow more bursts but may exceed API rate limits.",
        },
    )
    scope: Literal["client", "host"] = Field(
        default="client",
        description="Whether to apply limits per client instance or per host",
        title="Rate Limit Scope",
        examples=["client", "host"],
        json_schema_extra={
            "valid_values": ["client", "host"],
            "notes": "'client' applies a single rate limit to all requests. 'host' applies separate limits per destination host.",
        },
    )
    raise_on_limit: bool = Field(
        default=False,
        description="Whether to raise an exception when rate limit is exceeded instead of waiting",
        title="Raise On Limit",
        examples=[False, True],
        json_schema_extra={
            "notes": "When True, TokenBucketError is raised immediately when rate limit is exceeded. When False, requests will wait until enough tokens are available."
        },
    )

    @field_validator("calls_per_second")
    @classmethod
    def validate_calls_per_second(cls, v):
        """Validate calls per second rate."""
        if v < 1.0:
            import logging

            logging.info(
                f"Low calls_per_second ({v}) means less than one call per second. "
                f"This is {1 / v:.1f} seconds between requests. "
                f"Ensure this is intentional for very rate-limited APIs."
            )
        elif v > 100.0:
            import logging

            logging.warning(
                f"Very high calls_per_second ({v}) may overload target services. "
                f"Consider if you really need this rate."
            )
        return v

    @field_validator("max_burst")
    @classmethod
    def validate_max_burst(cls, v, info):
        """Validate max burst size."""
        calls_per_second = info.data.get("calls_per_second", 10.0)

        # Burst should be proportional to rate
        if v < calls_per_second:
            import logging

            logging.info(
                f"max_burst ({v}) is less than calls_per_second ({calls_per_second}). "
                f"This is unusual and may cause rate limiting to be too strict."
            )
        elif v > calls_per_second * 10:
            import logging

            logging.info(
                f"max_burst ({v}) is more than 10x calls_per_second ({calls_per_second}). "
                f"This may allow large request spikes that could trigger API limits."
            )

        return v


class CircuitBreakerConfig(BaseModel):
    """
    Configuration for the circuit breaker pattern.

    This class configures the circuit breaker middleware, which helps prevent cascading
    failures by temporarily stopping requests to endpoints that are experiencing problems.
    The circuit breaker has three states: closed (normal operation), open (requests blocked),
    and half-open (testing if the service has recovered).

    Attributes:
        enabled: Whether the circuit breaker is enabled
        failure_threshold: Number of failures before the circuit opens
        recovery_timeout: Time in seconds to wait before trying the service again
        half_open_attempts: Number of requests to allow during half-open state
        failure_statuses: HTTP status codes to consider as failures
        failure_exceptions: Exception types to consider as failures
        scope: Whether to apply the breaker per client instance or per host
        excluded_paths: URL paths that should not trigger the circuit breaker

    Examples:
        Basic circuit breaker configuration:
        ```python
        cb_config = CircuitBreakerConfig()  # Default settings
        ```

        Strict circuit breaker for critical services:
        ```python
        from rehttpx.errors import HttpConnectionError, RequestTimeoutError

        cb_config = CircuitBreakerConfig(
            enabled=True,
            failure_threshold=3,           # Open after just 3 failures
            recovery_timeout=60.0,         # Wait 1 minute before trying again
            half_open_attempts=1,          # Only allow 1 test request in half-open
            failure_statuses=[500, 503],   # Only consider these as failures
            failure_exceptions=[           # Network errors are failures
                HttpConnectionError,
                RequestTimeoutError
            ]
        )
        ```

        Host-scoped circuit breaker with exclusions:
        ```python
        cb_config = CircuitBreakerConfig(
            scope="host",                  # Separate circuit breaker per host
            excluded_paths=[
                "/health",                 # Don't count health checks as failures
                "/status"
            ]
        )
        ```

        Disable circuit breaker:
        ```python
        cb_config = CircuitBreakerConfig(enabled=False)
        ```
    """

    enabled: bool = Field(
        default=True,
        description="Whether the circuit breaker is enabled",
        title="Enabled",
        examples=[True, False],
        json_schema_extra={
            "notes": "Master switch for circuit breaker. Set to False to disable circuit breaking."
        },
    )
    failure_threshold: int = Field(
        default=5,
        ge=1,
        description="Number of failures before opening circuit",
        title="Failure Threshold",
        examples=[5, 10, 3],
        json_schema_extra={
            "minimum": 1,
            "recommended_range": [3, 10],
            "notes": "How many failures must occur before the circuit opens. Lower values make the breaker more sensitive.",
        },
    )
    recovery_timeout: float = Field(
        default=30.0,
        gt=0,
        description="Time in seconds to wait before retrying",
        title="Recovery Timeout",
        examples=[30.0, 60.0, 300.0],
        json_schema_extra={
            "minimum": 1.0,
            "recommended_range": [15.0, 300.0],
            "notes": "How long to wait in 'open' state before attempting recovery. Should be long enough for transient issues to resolve.",
        },
    )
    half_open_attempts: int = Field(
        default=3,
        ge=1,
        description="Number of attempts to allow during half-open state",
        title="Half-Open Attempts",
        examples=[3, 1, 5],
        json_schema_extra={
            "minimum": 1,
            "recommended_range": [1, 5],
            "notes": "How many test requests to allow when testing if service has recovered. Lower values reduce impact if still failing.",
        },
    )
    failure_statuses: List[int] = Field(
        default_factory=lambda: [500, 502, 503, 504],
        description="HTTP status codes to count as failures",
        title="Failure Status Codes",
        examples=[[500, 502, 503, 504], [500, 503]],
        json_schema_extra={
            "recommended_values": [500, 502, 503, 504],
            "notes": "HTTP status codes that indicate server failures. Typically 5xx codes. 4xx codes usually indicate client errors, not server issues.",
        },
    )
    failure_exceptions: List[Type[Exception]] = Field(
        default_factory=lambda: [],
        description="Exception types to count as failures",
        title="Failure Exceptions",
        json_schema_extra={
            "notes": "Exception types that indicate server failures. Typically connection or timeout errors."
        },
    )
    scope: Literal["client", "host"] = Field(
        default="host",
        description="Whether to apply circuit breaker per client instance or per host",
        title="Circuit Breaker Scope",
        examples=["host", "client"],
        json_schema_extra={
            "valid_values": ["client", "host"],
            "notes": "'client' uses a single circuit breaker for all destinations. 'host' uses separate circuit breakers per host.",
        },
    )
    excluded_paths: List[str] = Field(
        default_factory=list,
        description="URL paths that should not trigger the circuit breaker",
        title="Excluded Paths",
        examples=[["/health", "/status", "/metrics"]],
        json_schema_extra={
            "notes": "Paths that should not count as failures or be blocked when circuit is open. Often includes monitoring endpoints."
        },
    )

    @field_validator("failure_threshold", "half_open_attempts")
    @classmethod
    def validate_threshold_values(cls, v, info):
        """Validate threshold values."""
        field_name = info.field_name

        if field_name == "failure_threshold":
            if v == 1:
                import logging

                logging.warning(
                    "failure_threshold=1 means circuit will open on first failure. "
                    "This is very sensitive and may cause unnecessary outages."
                )
            elif v > 20:
                import logging

                logging.warning(
                    f"High failure_threshold ({v}) may cause too many failures "
                    f"before circuit opens. Consider a lower value for faster protection."
                )

        if field_name == "half_open_attempts" and v > 10:
            import logging

            logging.warning(
                f"High half_open_attempts ({v}) may overwhelm recovering services. "
                f"Consider a lower value for gentler recovery testing."
            )

        return v

    @field_validator("recovery_timeout")
    @classmethod
    def validate_recovery_timeout(cls, v):
        """Validate recovery timeout."""
        if v < 5.0:
            import logging

            logging.warning(
                f"Short recovery_timeout ({v}s) may not allow enough time for "
                f"services to recover, leading to rapid re-opening of circuits."
            )
        elif v > 600.0:
            import logging

            logging.info(
                f"Long recovery_timeout ({v}s) means long outages after failures. "
                f"Consider a shorter value if your services recover quickly."
            )
        return v

    @field_validator("failure_statuses")
    @classmethod
    def validate_failure_statuses(cls, v):
        """Validate failure status codes."""
        if not v:
            return v

        # Warn about non-5xx status codes
        non_server_errors = [s for s in v if not (500 <= s < 600)]
        if non_server_errors:
            codes_str = ", ".join(map(str, non_server_errors))
            import logging

            logging.info(
                f"Non-5xx status codes ({codes_str}) in failure_statuses may not indicate "
                f"server issues. Consider if these should really trip the circuit breaker."
            )

        return v


class TLSConfig(BaseModel):
    """
    Configuration for TLS/SSL security settings.

    This class configures how TLS/SSL connections are established and validated,
    allowing fine-grained control over security settings, certificate verification,
    and custom certificate authorities.

    Attributes:
        verify: Whether to verify server certificates (True, False, or path to CA bundle)
        cert: Client certificate for mutual TLS (path to cert file or tuple of cert and key paths)
        trust_env: Whether to trust environment variables for SSL configuration
        ssl_context: Optional preconfigured SSLContext instance to use
        http2_upgrade: Whether to attempt HTTP/2 upgrade on TLS connections
        ca_certs: List of CA certificates to use for verification

    Examples:
        Basic TLS with certificate verification:
        ```python
        tls_config = TLSConfig(
            verify=True  # Default - verify certificates using system CA bundle
        )
        ```

        Disable certificate verification (not recommended for production):
        ```python
        tls_config = TLSConfig(
            verify=False  # Skip certificate verification
        )
        ```

        Custom CA certificates:
        ```python
        tls_config = TLSConfig(
            verify="/path/to/ca-bundle.pem"  # Use specific CA bundle
        )
        ```

        Client certificate for mutual TLS:
        ```python
        tls_config = TLSConfig(
            verify=True,
            cert="/path/to/client.pem"  # Client certificate
        )
        ```

        Client certificate with separate key file:
        ```python
        tls_config = TLSConfig(
            verify=True,
            cert=("/path/to/client.crt", "/path/to/client.key")  # Certificate and key
        )
        ```
    """

    verify: Union[bool, str] = Field(
        default=True,
        description="Whether to verify server certificates (True, False, or path to CA bundle)",
        title="Verify Certificates",
        examples=[True, False, "/path/to/ca-bundle.pem"],
        json_schema_extra={
            "notes": "True uses system CA certificates, False disables verification (insecure), or specify a path to a CA bundle file."
        },
    )
    cert: Optional[Union[str, Tuple[str, str]]] = Field(
        default=None,
        description="Client certificate for mutual TLS (path to cert file or tuple of cert and key paths)",
        title="Client Certificate",
        examples=[
            "/path/to/client.pem",
            "('/path/to/client.crt', '/path/to/client.key')",
        ],
        json_schema_extra={
            "notes": "Used for mutual TLS authentication. Can be a path to a certificate file, or a tuple of (cert, key) paths."
        },
    )
    trust_env: bool = Field(
        default=True,
        description="Whether to trust environment variables for SSL configuration",
        title="Trust Environment",
        examples=[True, False],
        json_schema_extra={
            "notes": "When True, respects SSL_CERT_FILE, SSL_CERT_DIR and other environment variables for SSL configuration."
        },
    )
    ssl_context: Optional[Any] = Field(
        default=None,
        description="Preconfigured SSLContext instance to use for connections",
        title="SSL Context",
        json_schema_extra={
            "notes": "Advanced usage only. Allows complete control over SSL configuration using a pre-configured ssl.SSLContext."
        },
    )
    http2_upgrade: Optional[bool] = Field(
        default=None,
        description="Whether to attempt HTTP/2 upgrade on TLS connections",
        title="HTTP/2 Upgrade",
        examples=[True, False],
        json_schema_extra={
            "notes": "When True, attempts HTTP/2 upgrade over TLS. When None, follows the http2 setting in ConnectionConfig."
        },
    )
    ca_certs: List[str] = Field(
        default_factory=list,
        description="List of CA certificates to use for verification",
        title="CA Certificates",
        examples=[["/path/to/ca1.pem", "/path/to/ca2.pem"]],
        json_schema_extra={
            "notes": "Additional CA certificates to use for verification. Useful for adding custom CAs without replacing the system bundle."
        },
    )

    @field_validator("verify")
    @classmethod
    def validate_verify(cls, v):
        """Validate the verify parameter."""
        if isinstance(v, str) and not v:
            # Empty string is not valid
            import logging

            logging.warning(
                "Empty string is not a valid value for 'verify'. "
                "Use True for system CA bundle, False to disable verification, "
                "or a path to a CA bundle file."
            )
            return True

        if isinstance(v, str):
            # Check if the path exists
            import os

            if not os.path.exists(v):
                import logging

                logging.warning(
                    f"CA bundle file at '{v}' does not exist. "
                    f"Certificate verification may fail."
                )

        return v

    @field_validator("cert")
    @classmethod
    def validate_cert(cls, v):
        """Validate the cert parameter."""
        if v is None:
            return v

        import os

        if isinstance(v, str):
            # Single file path
            if not os.path.exists(v):
                import logging

                logging.warning(
                    f"Client certificate file at '{v}' does not exist. "
                    f"Certificate-based authentication will fail."
                )
        elif isinstance(v, tuple) and len(v) == 2:
            # (cert, key) tuple
            cert_path, key_path = v

            if not os.path.exists(cert_path):
                import logging

                logging.warning(
                    f"Client certificate file at '{cert_path}' does not exist. "
                    f"Certificate-based authentication will fail."
                )

            if not os.path.exists(key_path):
                import logging

                logging.warning(
                    f"Client key file at '{key_path}' does not exist. "
                    f"Certificate-based authentication will fail."
                )
        else:
            # Invalid type
            import logging

            logging.warning(
                f"Invalid cert value: {v}. Must be a string path or tuple of (cert_path, key_path)."
            )

        return v


class ProxyConfig(BaseModel):
    """
    Configuration for HTTP proxies.

    This class configures proxies for HTTP requests, allowing traffic to be routed through
    intermediate servers. Proxies can be used for various purposes including security,
    caching, accessing restricted resources, or anonymizing requests.

    Attributes:
        url: The URL of the proxy server (e.g. "http://proxy.example.com:8080")
        headers: Optional headers to send to the proxy server for authentication
        no_proxy: List of domains or IPs that should bypass the proxy
        trust_env: Whether to trust environment variables for proxy configuration

    Examples:
        Basic proxy configuration:
        ```python
        proxy_config = ProxyConfig(
            url="http://proxy.example.com:3128"  # Standard HTTP proxy
        )
        ```

        Authenticated proxy:
        ```python
        proxy_config = ProxyConfig(
            url="http://proxy.example.com:3128",
            headers={"Proxy-Authorization": "Basic dXNlcjpwYXNz"}  # Base64 encoded credentials
        )
        ```

        SOCKS5 proxy:
        ```python
        proxy_config = ProxyConfig(
            url="socks5://proxy.example.com:1080"  # SOCKS5 proxy
        )
        ```

        Environment-based proxy with exceptions:
        ```python
        proxy_config = ProxyConfig(
            trust_env=True,                  # Use HTTP_PROXY, HTTPS_PROXY env vars
            no_proxy=["localhost", "127.0.0.1", ".internal.example.com"]  # Skip proxy for these
        )
        ```
    """

    url: Optional[HttpUrl] = Field(
        default=None,
        description="The URL of the proxy server",
        title="Proxy URL",
        examples=["http://proxy.example.com:8080", "socks5://proxy.example.com:1080"],
        json_schema_extra={
            "notes": "Can be HTTP, HTTPS, or SOCKS5 proxy. If None, no proxy will be used unless trust_env=True."
        },
    )
    headers: Optional[Dict[str, str]] = Field(
        default=None,
        description="Headers to send to the proxy server (e.g., for authentication)",
        title="Proxy Headers",
        examples=[{"Proxy-Authorization": "Basic dXNlcjpwYXNz"}],
        json_schema_extra={
            "notes": "Commonly used for proxy authentication. Consider using environment variables for sensitive auth info."
        },
    )
    no_proxy: List[str] = Field(
        default_factory=list,
        description="List of domains or IPs that should bypass the proxy",
        title="No Proxy List",
        examples=[["localhost", "127.0.0.1", ".internal.domain", "192.168.0.0/16"]],
        json_schema_extra={
            "notes": "Supports domain names, IP addresses, and CIDR notation. Domains with leading dot match subdomains."
        },
    )
    trust_env: bool = Field(
        default=False,
        description="Whether to trust environment variables for proxy configuration",
        title="Trust Environment",
        examples=[False, True],
        json_schema_extra={
            "notes": "When True, uses HTTP_PROXY, HTTPS_PROXY, and NO_PROXY environment variables if set. Default is False for security in shared environments."
        },
    )

    @field_validator("url")
    @classmethod
    def validate_proxy_url(cls, v):
        """Validate the proxy URL."""
        if v is not None:
            # Convert pydantic HttpUrl to string
            v = str(v)

            # Check for supported protocols
            supported_schemes = ["http", "https", "socks5", "socks5h"]
            scheme = v.split("://")[0] if "://" in v else ""

            if scheme not in supported_schemes:
                import logging

                logging.warning(
                    f"Proxy URL scheme '{scheme}' may not be supported. "
                    f"Supported schemes are: {', '.join(supported_schemes)}."
                )

        return v

    @field_validator("no_proxy")
    @classmethod
    def validate_no_proxy(cls, v):
        """Validate no_proxy list entries."""
        if v:
            import ipaddress

            for entry in v:
                if "/" in entry:  # CIDR notation
                    try:
                        ipaddress.ip_network(entry, strict=False)
                    except ValueError:
                        import logging

                        logging.warning(
                            f"Invalid CIDR notation in no_proxy list: '{entry}'. "
                            f"This may not work as expected."
                        )

        return v


class ConnectionConfig(BaseModel):
    """
    Configuration for connection pooling and limits.

    This class configures the connection pooling behavior, controlling how connections
    are established, reused, and managed. Connection pooling can significantly improve
    performance by reusing existing connections instead of creating new ones for each request.

    Attributes:
        max_connections: Maximum number of connections allowed across all hosts
        max_keepalive_connections: Maximum number of idle connections to keep in the pool
        keepalive_expiry: Time in seconds to keep idle connections before closing them
        max_connections_per_host: Maximum number of connections per host
        http1_max_connections_per_host: Maximum HTTP/1.1 connections per host
        http2_max_connections_per_host: Maximum HTTP/2 streams per connection per host
        http2: Whether to enable HTTP/2 support
        local_address: Optional local address to bind connections to
        uds: Optional Unix Domain Socket path to use for connections
        network_interface: Optional network interface to use for connections
        retries: Number of times to retry connection establishment

    Examples:
        Basic connection configuration with default values:
        ```python
        conn_config = ConnectionConfig()  # Default connection settings
        ```

        High-performance connection pool for many concurrent requests:
        ```python
        conn_config = ConnectionConfig(
            max_connections=200,             # Allow up to 200 total connections
            max_keepalive_connections=50,    # Keep 50 idle connections in the pool
            keepalive_expiry=300.0,          # Keep idle connections for 5 minutes
            max_connections_per_host=20      # Limit to 20 connections per host
        )
        ```

        HTTP/2 optimized configuration:
        ```python
        conn_config = ConnectionConfig(
            http2=True,                      # Enable HTTP/2 support
            http2_max_connections_per_host=100,  # Allow up to 100 streams per HTTP/2 connection
            max_connections=50               # Fewer total connections needed with HTTP/2
        )
        ```

        Custom network configuration:
        ```python
        conn_config = ConnectionConfig(
            local_address="192.168.1.10",    # Bind to specific local IP
            network_interface="eth0",        # Use specific network interface
            retries=5                        # Retry connection establishment up to 5 times
        )
        ```
    """

    max_connections: int = Field(
        default=100,
        ge=1,
        description="Maximum number of connections allowed across all hosts",
        title="Max Connections",
        examples=[100, 200, 50],
        json_schema_extra={
            "minimum": 1,
            "recommended_range": [50, 200],
            "notes": "Controls total number of connections the client can make. Higher values allow more concurrent requests but consume more resources.",
        },
    )
    max_keepalive_connections: int = Field(
        default=20,
        ge=0,
        description="Maximum number of idle connections to keep in the pool",
        title="Max Keepalive Connections",
        examples=[20, 50, 10],
        json_schema_extra={
            "minimum": 0,
            "recommended_range": [10, 100],
            "notes": "Controls how many idle connections to maintain. Higher values improve performance for bursty workloads but consume more resources.",
        },
    )
    keepalive_expiry: float = Field(
        default=300.0,
        ge=0.0,
        description="Time in seconds to keep idle connections before closing them",
        title="Keepalive Expiry",
        examples=[300.0, 600.0, 60.0],
        json_schema_extra={
            "minimum": 0.0,
            "recommended_range": [60.0, 600.0],
            "notes": "How long to keep idle connections in the pool. Longer values reduce connection overhead but may waste resources on unused connections.",
        },
    )
    max_connections_per_host: Optional[int] = Field(
        default=10,
        ge=1,
        description="Maximum number of connections per host (applies to both HTTP/1.1 and HTTP/2 if specific values not provided)",
        title="Max Connections Per Host",
        examples=[10, 20, 5],
        json_schema_extra={
            "minimum": 1,
            "recommended_range": [5, 20],
            "notes": "Limits connections to any single host. Prevents overwhelming any individual server.",
        },
    )
    http1_max_connections_per_host: Optional[int] = Field(
        default=None,
        ge=1,
        description="Maximum HTTP/1.1 connections per host (overrides max_connections_per_host for HTTP/1.1)",
        title="HTTP/1.1 Max Connections Per Host",
        examples=[10, 20, 5],
        json_schema_extra={
            "minimum": 1,
            "recommended_range": [5, 20],
            "notes": "Specific limit for HTTP/1.1 connections per host. If None, uses max_connections_per_host.",
        },
    )
    http2_max_connections_per_host: Optional[int] = Field(
        default=None,
        ge=1,
        description="Maximum HTTP/2 streams per connection per host (overrides max_connections_per_host for HTTP/2)",
        title="HTTP/2 Max Connections Per Host",
        examples=[100, 50, 200],
        json_schema_extra={
            "minimum": 1,
            "recommended_range": [50, 200],
            "notes": "Controls maximum concurrent streams per HTTP/2 connection. Higher values allow more concurrent requests over a single connection.",
        },
    )
    http2: bool = Field(
        default=False,
        description="Whether to enable HTTP/2 support",
        title="HTTP/2 Support",
        examples=[True, False],
        json_schema_extra={
            "notes": "Enables HTTP/2 protocol support. HTTP/2 allows multiplexing multiple requests over a single connection, improving performance. Requires installing httpx with the [http2] extra."
        },
    )
    local_address: Optional[str] = Field(
        default=None,
        description="Optional local address to bind connections to",
        title="Local Address",
        examples=["192.168.1.10", "10.0.0.5"],
        json_schema_extra={
            "notes": "Bind connections to a specific local IP address. Useful for multi-homed hosts or specific routing requirements."
        },
    )
    uds: Optional[str] = Field(
        default=None,
        description="Optional Unix Domain Socket path to use for connections",
        title="Unix Domain Socket",
        examples=["/var/run/api.sock", "/tmp/http.sock"],
        json_schema_extra={
            "notes": "Use a Unix Domain Socket instead of TCP. Can improve performance for local connections. Only available on Unix-like systems."
        },
    )
    network_interface: Optional[str] = Field(
        default=None,
        description="Optional network interface to use for connections",
        title="Network Interface",
        examples=["eth0", "wlan0"],
        json_schema_extra={
            "notes": "Use a specific network interface for connections. Useful for routing through specific interfaces on multi-homed hosts."
        },
    )
    retries: int = Field(
        default=2,
        ge=0,
        description="Number of times to retry connection establishment",
        title="Connection Establishment Retries",
        examples=[2, 3, 5],
        json_schema_extra={
            "minimum": 0,
            "recommended_range": [1, 5],
            "notes": "How many times to retry establishing a connection before giving up. Only affects initial connection, not request retries.",
        },
    )

    @field_validator("max_keepalive_connections")
    @classmethod
    def validate_max_keepalive_connections(cls, v, info):
        """Validate that max_keepalive_connections is sensible relative to max_connections."""
        max_connections = info.data.get("max_connections", 100)

        if v > max_connections:
            import logging

            logging.warning(
                f"max_keepalive_connections ({v}) is greater than max_connections ({max_connections}). "
                f"This doesn't make sense as you can't keep more idle connections than total connections. "
                f"Setting max_keepalive_connections to max_connections."
            )
            return max_connections

        return v

    @field_validator("http1_max_connections_per_host", "http2_max_connections_per_host")
    @classmethod
    def validate_protocol_specific_limits(cls, v, info):
        """Validate protocol-specific connection limits."""
        if v is not None:
            field_name = info.field_name
            max_connections_per_host = info.data.get("max_connections_per_host")

            if max_connections_per_host is not None and v > max_connections_per_host:
                import logging

                logging.info(
                    f"{field_name} ({v}) is greater than max_connections_per_host ({max_connections_per_host}). "
                    f"This will effectively override max_connections_per_host for this protocol."
                )

        return v

    @field_validator("http2_max_connections_per_host")
    @classmethod
    def validate_http2_connection_limit(cls, v, info):
        """Validate HTTP/2 connection limit relative to HTTP/2 being enabled."""
        if v is not None and not info.data.get("http2", False):
            import logging

            logging.warning(
                f"http2_max_connections_per_host is set to {v}, but HTTP/2 is disabled. "
                f"This setting will have no effect unless http2=True."
            )

        return v

    @field_validator("uds", "local_address")
    @classmethod
    def validate_connection_binding(cls, v, info):
        """Validate connection binding options for compatibility."""
        if v is not None:
            field_name = info.field_name

            # Check if the other binding option is also set
            other_field = "local_address" if field_name == "uds" else "uds"
            other_value = info.data.get(other_field)

            if other_value is not None:
                import logging

                logging.warning(
                    f"Both {field_name} and {other_field} are set. This may cause unexpected behavior "
                    f"as these options are generally mutually exclusive. The library will use {field_name}."
                )

        return v


class MetricsConfig(BaseModel):
    """
    Configuration for request metrics collection.

    This class configures the metrics middleware, which collects and reports statistics
    about HTTP requests, response times, status codes, and middleware performance.
    Metrics can be used for monitoring, debugging, and performance analysis.

    Attributes:
        enabled: Whether metrics collection is enabled
        collect_timings: Whether to collect timing information
        collect_status_codes: Whether to track status code frequencies
        collect_middleware_stats: Whether to track middleware performance

    Examples:
        Basic metrics configuration:
        ```python
        metrics_config = MetricsConfig()  # All metrics enabled
        ```

        Minimal metrics collection:
        ```python
        metrics_config = MetricsConfig(
            enabled=True,
            collect_timings=True,          # Only collect timing information
            collect_status_codes=False,
            collect_middleware_stats=False
        )
        ```

        Disable metrics collection:
        ```python
        metrics_config = MetricsConfig(enabled=False)
        ```

        Custom metrics configuration:
        ```python
        metrics_config = MetricsConfig(
            enabled=True,
            collect_timings=True,
            collect_status_codes=True,
            collect_middleware_stats=True  # Include middleware performance stats
        )
        ```
    """

    enabled: bool = Field(
        default=True,
        description="Whether metrics collection is enabled",
        title="Enabled",
        examples=[True, False],
        json_schema_extra={
            "notes": "Master switch for metrics collection. Set to False to disable all metrics."
        },
    )
    collect_timings: bool = Field(
        default=True,
        description="Whether to collect timing information",
        title="Collect Timings",
        examples=[True, False],
        json_schema_extra={
            "notes": "Track request duration and other timing metrics. Minimal performance impact."
        },
    )
    collect_status_codes: bool = Field(
        default=True,
        description="Whether to track status code frequencies",
        title="Collect Status Codes",
        examples=[True, False],
        json_schema_extra={
            "notes": "Track frequency of different HTTP status codes. Helps identify API issues."
        },
    )
    collect_middleware_stats: bool = Field(
        default=True,
        description="Whether to track middleware performance",
        title="Collect Middleware Stats",
        examples=[True, False],
        json_schema_extra={
            "notes": "Track timing and performance of each middleware component. Slightly higher overhead but useful for debugging."
        },
    )

    @field_validator("enabled")
    @classmethod
    def validate_enabled(cls, v, info):
        """Validate enabled flag and show warnings for disabled metrics."""
        if not v:
            # Warn about all disabled metrics
            import logging

            logging.info(
                "All metrics collection is disabled. This will reduce observability "
                "but may slightly improve performance."
            )

        return v


class ClientConfig(BaseModel):
    """
    Main configuration for the AsyncHTTPClient.

    This is the main configuration class that brings together all the configuration
    options for the AsyncHTTPClient. It includes settings for the client itself as well
    as configurations for all middleware components.

    Attributes:
        base_url: Base URL for all requests
        timeout: Global timeout settings (float seconds or TimeoutConfig)
        default_headers: Headers to include in all requests
        raise_for_status: Whether to raise exceptions for HTTP errors
        retry: Configuration for retry middleware
        cache: Configuration for cache middleware
        auth: Authentication handler for all requests
        rate_limit: Configuration for rate limiting middleware
        circuit_breaker: Configuration for circuit breaker middleware
        metrics: Configuration for metrics collection
        follow_redirects: Whether to automatically follow redirects
        max_redirects: Maximum number of redirects to follow
        connection: Configuration for connection pooling and limits

    Examples:
        Basic client configuration:
        ```python
        client_config = ClientConfig(
            base_url="https://api.example.com/v1/"
        )
        ```

        Comprehensive client configuration:
        ```python
        from rehttpx.auth import BearerAuth

        client_config = ClientConfig(
            base_url="https://api.example.com/v1/",
            timeout=TimeoutConfig(
                connect=5.0,
                read=30.0,
                total=60.0
            ),
            default_headers={
                "User-Agent": "MyApp/1.0",
                "Accept": "application/json"
            },
            raise_for_status=False,  # Return errors in Result instead of raising
            auth=BearerAuth("api_token_here"),
            follow_redirects=True,
            max_redirects=5
        )
        ```

        Client with custom middleware configurations:
        ```python
        client_config = ClientConfig(
            base_url="https://api.example.com/v1/",
            # Configure cache with Redis backend
            cache=CacheConfig(
                enabled=True,
                backend=RedisCacheOptions(
                    host="redis.internal",
                    port=6379
                )
            ),
            # Configure retries
            retry=RetryConfig(
                max_retries=3,
                backoff_factor=0.5
            ),
            # Configure rate limiting
            rate_limit=RateLimitConfig(
                calls_per_second=5.0,
                scope="host"
            ),
            # Configure circuit breaker
            circuit_breaker=CircuitBreakerConfig(
                failure_threshold=5,
                recovery_timeout=30.0
            )
        )
        ```

        Minimal client with most middleware disabled:
        ```python
        client_config = ClientConfig(
            base_url="https://api.example.com/v1/",
            timeout=10.0,  # Simple 10-second timeout
            retry=None,    # Disable retry middleware
            cache=None,    # Disable cache middleware
            rate_limit=RateLimitConfig(enabled=False),
            circuit_breaker=CircuitBreakerConfig(enabled=False),
            metrics=MetricsConfig(enabled=False)
        )
        ```
    """

    base_url: HttpUrl = Field(
        description="Base URL for all requests",
        title="Base URL",
        examples=["https://api.example.com/v1/", "https://production.api.com/"],
        json_schema_extra={
            "notes": "All relative URLs will be resolved against this base URL. Should include the scheme, host, and base path."
        },
    )
    timeout: Union[float, TimeoutConfig] = Field(
        default_factory=TimeoutConfig,
        description="Global timeout settings (float seconds or TimeoutConfig)",
        title="Timeout",
        examples=[30.0, "TimeoutConfig(connect=5.0, read=30.0, total=60.0)"],
        json_schema_extra={
            "notes": "Controls request timeouts. Can be a simple float (seconds) or detailed TimeoutConfig."
        },
    )
    default_headers: Optional[Dict[str, str]] = Field(
        default_factory=lambda: {
            "User-Agent": "rehttpx/1.0",
            "Accept": "application/json",
        },
        description="Headers to include in all requests",
        title="Default Headers",
        examples=[{"User-Agent": "MyApp/1.0", "Accept": "application/json"}],
        json_schema_extra={
            "notes": "Headers sent with every request. Common headers include User-Agent, Accept, Content-Type."
        },
    )
    raise_for_status: bool = Field(
        default=True,
        description="Automatically raise exceptions for HTTP errors instead of returning them in Result",
        title="Raise For Status",
        examples=[True, False],
        json_schema_extra={
            "notes": "When True, HTTP status errors raise exceptions immediately. When False, errors are returned in the Result object."
        },
    )
    retry: Optional[RetryConfig] = Field(
        default_factory=RetryConfig,
        description="Configuration for retry middleware",
        title="Retry Configuration",
        json_schema_extra={
            "notes": "Controls automatic retry behavior. Set to None to disable retries completely."
        },
    )
    cache: Optional[CacheConfig] = Field(
        default_factory=lambda: CacheConfig(backend=MemoryCacheOptions()),
        description="Configuration for cache middleware",
        title="Cache Configuration",
        json_schema_extra={
            "notes": "Controls response caching behavior. A memory cache is used by default. Set to None to disable caching completely."
        },
    )
    auth: Optional[httpx.Auth] = Field(
        default=None,
        description="Authentication handler for all requests",
        title="Authentication",
        json_schema_extra={
            "notes": "Global authentication handler. Use httpx.BasicAuth, httpx.DigestAuth, or custom auth classes."
        },
    )
    rate_limit: Optional[RateLimitConfig] = Field(
        default_factory=RateLimitConfig,
        description="Configuration for rate limiting middleware",
        title="Rate Limit Configuration",
        json_schema_extra={
            "notes": "Controls client-side rate limiting. Set to None to disable rate limiting completely."
        },
    )
    circuit_breaker: Optional[CircuitBreakerConfig] = Field(
        default_factory=CircuitBreakerConfig,
        description="Configuration for circuit breaker middleware",
        title="Circuit Breaker Configuration",
        json_schema_extra={
            "notes": "Controls circuit breaker behavior. Set to None to disable circuit breaking completely."
        },
    )
    metrics: MetricsConfig = Field(
        default_factory=MetricsConfig,
        description="Configuration for metrics collection",
        title="Metrics Configuration",
        json_schema_extra={
            "notes": "Controls metrics collection. Cannot be disabled completely, but can be turned off via metrics.enabled=False."
        },
    )
    follow_redirects: bool = Field(
        default=True,
        description="Whether to follow redirects automatically",
        title="Follow Redirects",
        examples=[True, False],
        json_schema_extra={
            "notes": "When True, redirects (301, 302, etc.) are followed automatically. When False, redirect responses are returned as-is."
        },
    )
    max_redirects: int = Field(
        default=10,
        description="Maximum number of redirects to follow",
        title="Max Redirects",
        examples=[10, 5, 20],
        json_schema_extra={
            "minimum": 1,
            "recommended_range": [5, 20],
            "notes": "Limits redirect chains to prevent infinite redirect loops. Only relevant when follow_redirects=True.",
        },
    )
    connection: ConnectionConfig = Field(
        default_factory=ConnectionConfig,
        description="Configuration for connection pooling and limits",
        title="Connection Configuration",
        json_schema_extra={
            "notes": "Controls how connections are established, reused, and managed. Important for performance optimization."
        },
    )
    proxy: Optional[ProxyConfig] = Field(
        default=None,
        description="Configuration for HTTP proxies",
        title="Proxy Configuration",
        json_schema_extra={
            "notes": "Controls proxy settings. Set to None to disable proxy usage completely (ignoring environment variables)."
        },
    )
    tls: Optional[TLSConfig] = Field(
        default_factory=TLSConfig,
        description="Configuration for TLS/SSL security settings",
        title="TLS Configuration",
        json_schema_extra={
            "notes": "Controls TLS/SSL certificate verification, client certificates, and security settings."
        },
    )

    @field_validator("max_redirects")
    @classmethod
    def validate_max_redirects(cls, v, info):
        """Validate max redirects configuration."""
        follow_redirects = info.data.get("follow_redirects", True)

        if not follow_redirects and v != 10:  # Default value check
            pass  # Informational, config is still valid
        elif v > 30:
            pass  # Informational, config is still valid

        return v

    @field_validator("default_headers")
    @classmethod
    def validate_default_headers(cls, v):
        """Validate default headers."""
        if not v:
            return v

        # Check for sensitive headers that shouldn't be hardcoded
        sensitive_headers = ["Authorization", "Cookie", "Set-Cookie"]
        for header in sensitive_headers:
            if header.lower() in [h.lower() for h in v.keys()]:
                pass  # Informational, config is still valid

        # Check for common useful headers
        if not any(h.lower() == "user-agent" for h in v.keys()):
            pass  # Informational, config is still valid

        return v

    model_config = {
        "arbitrary_types_allowed": True,
    }

    @field_validator("base_url", mode="before")
    @classmethod
    def validate_base_url(cls, v: Any) -> str:
        if isinstance(v, HttpUrl):
            return str(v)
        if isinstance(v, str):
            try:
                # Ensure it's a valid URL and add a trailing slash if missing
                parsed = HttpUrl(v)
                return str(parsed) if str(parsed).endswith("/") else str(parsed) + "/"
            except ValidationError as e:
                raise ValueError(f"Invalid base_url: {v}") from e
        raise ValueError(f"Invalid type for base_url: {type(v)}")

    @field_validator("timeout", mode="before")
    @classmethod
    def validate_timeout(cls, v: Any) -> Union[float, TimeoutConfig]:
        if isinstance(v, (int, float)):
            if v <= 0:
                raise ValueError("Timeout must be positive")
            return float(v)
        if isinstance(v, dict):
            return TimeoutConfig(**v)
        if isinstance(v, TimeoutConfig):
            return v
        raise ValueError("Invalid timeout configuration")
