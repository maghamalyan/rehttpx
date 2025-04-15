"""
Configuration module for rehttpx client and middleware components.

This module defines the configuration models for all rehttpx components, using Pydantic
for validation and type safety. The main ClientConfig class composes all sub-configurations
and serves as the primary configuration entry point for the Client.

Each middleware component has its own configuration class with sensible defaults, and
the configuration classes provide field validation to ensure correctness. The module
also defines configuration for different cache backends and other components.
"""

from dataclasses import dataclass, field
from typing import Callable, Dict, List, Literal, Optional, Type, Union, Any, Tuple

import httpx
from pydantic import (
    HttpUrl,
    SecretStr,
    ValidationError,
)


@dataclass
class TimeoutConfig:
    """
    Configuration for request timeouts with granular control.

    This class allows you to configure timeouts for different stages of the request
    lifecycle to ensure proper resource management and responsiveness.

    Attributes:
        connect: Timeout for establishing a connection to the server (in seconds).
            Minimum value: 0.1
            Recommended range: 3.0-15.0
            Examples: 5.0, 10.0, 30.0
            Note: Values below 1.0 may be too aggressive for most networks. For high-latency
            networks, consider values around 10-15 seconds.

        read: Timeout for receiving data from the server (in seconds).
            Minimum value: 0.1
            Recommended range: 15.0-60.0
            Examples: 30.0, 60.0, 120.0
            Note: Should be proportional to the expected response size. For APIs that
            return large payloads, consider increasing this value.

        write: Timeout for sending data to the server (in seconds).
            Minimum value: 0.1
            Recommended range: 15.0-60.0
            Examples: 30.0, 60.0
            Note: Should be proportional to the request payload size. For file uploads,
            consider increasing this value.

        pool: Timeout for acquiring a connection from the pool (in seconds).
            Minimum value: 0.1
            Recommended range: 3.0-10.0
            Examples: 5.0, 10.0
            Note: If this times out frequently, consider increasing the pool size or
            investigating connection leaks.

        total: Optional total timeout for the entire request (in seconds).
            Minimum value: 0.1
            Recommended range: 30.0-300.0
            Examples: 60.0, 120.0, 300.0
            Note: Controls the maximum duration for the entire request. Should be greater than
            the sum of connect and read timeouts.

        default_per_attempt: When using retry middleware, timeout per individual attempt (in seconds).
            If not set, the regular timeouts are used for each attempt.
            Minimum value: 0.1
            Recommended range: 5.0-30.0
            Examples: 15.0, 30.0
            Note: Should be lower than the standard timeouts to prevent the total time from
            becoming too large when retrying.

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

    connect: float = field(default=5.0)
    read: float = field(default=30.0)
    write: float = field(default=30.0)
    pool: float = field(default=5.0)
    total: Optional[float] = field(default=60.0)
    default_per_attempt: Optional[float] = field(default=None)

    def __post_init__(self):
        """Validate timeout values after initialization."""
        # Validate minimum values
        if self.connect is not None and self.connect < 0.1:
            raise ValueError(
                f"connect timeout must be at least 0.1 seconds, got {self.connect}"
            )
        if self.read is not None and self.read < 0.1:
            raise ValueError(
                f"read timeout must be at least 0.1 seconds, got {self.read}"
            )
        if self.write is not None and self.write < 0.1:
            raise ValueError(
                f"write timeout must be at least 0.1 seconds, got {self.write}"
            )
        if self.pool is not None and self.pool < 0.1:
            raise ValueError(
                f"pool timeout must be at least 0.1 seconds, got {self.pool}"
            )
        if self.total is not None and self.total < 0.1:
            raise ValueError(
                f"total timeout must be at least 0.1 seconds, got {self.total}"
            )
        if self.default_per_attempt is not None and self.default_per_attempt < 0.1:
            raise ValueError(
                f"default_per_attempt timeout must be at least 0.1 seconds, got {self.default_per_attempt}"
            )


@dataclass
class RetryConfig:
    """
    Configuration for request retry behavior.

    This class configures the retry middleware which automatically retries failed
    HTTP requests based on configurable policies. It's designed to handle transient
    failures like network issues, server errors, and rate limiting with intelligent
    retry logic.

    Attributes:
        max_retries: Maximum number of retry attempts (0 disables retries).
            Minimum value: 0
            Recommended range: 1-5
            Examples: 3, 5, 0
            Note: Set to 0 to disable retries. Values above 5 are rarely useful and may
            overload servers.

        retry_statuses: HTTP status codes that should trigger a retry.
            Valid values: Any HTTP status code between 400-599
            Recommended values: [429, 500, 502, 503, 504]
            Examples: [429, 500, 502, 503, 504], [500, 502, 503]
            Note: 429 indicates rate limiting, 5xx codes indicate server errors.
            Typically don't retry 4xx except 429.

        retry_methods: HTTP methods that are safe to retry.
            Valid values: GET, HEAD, OPTIONS, DELETE, PUT, POST, PATCH
            Recommended values: GET, HEAD, OPTIONS
            Examples: ["GET", "HEAD", "OPTIONS"], ["GET", "HEAD", "OPTIONS", "DELETE", "PUT"]
            Note: Only retry idempotent methods by default. DELETE/PUT/POST/PATCH may
            cause side effects if retried.

        retry_exceptions: Exception types that should trigger a retry.
            Note: Common network-related exceptions are added by default, but can be
            customized here.

        backoff_factor: Base delay factor for exponential backoff (in seconds).
            Minimum value: 0
            Recommended range: 0.1-1.0
            Examples: 0.3, 0.5, 1.0
            Note: Delay formula: {backoff_factor} * (2 ** {retry_number}). Higher values
            mean longer waits between retries.

        max_backoff: Maximum delay for exponential backoff (in seconds).
            Minimum value: 0
            Recommended range: 30.0-120.0
            Examples: 30.0, 60.0, 120.0
            Note: Caps exponential backoff to prevent excessively long delays.

        jitter_ratio: Maximum random fractional jitter to add to backoff.
            Minimum value: 0
            Maximum value: 1.0
            Recommended range: 0.1-0.3
            Examples: 0.1, 0.2, 0.5
            Note: Adds randomness to backoff to prevent request thundering herd.
            0.1 means ±10% variation.

        respect_retry_after_header: Whether to respect Retry-After headers.
            Examples: True, False
            Note: When True, the retry delay will be taken from the Retry-After header if present.

        use_per_attempt_timeout: Whether to use different timeouts for retried attempts.
            Examples: True, False
            Note: When True, retries will use a shorter timeout calculated from
            per_attempt_timeout_factor.

        per_attempt_timeout_factor: Factor to multiply the timeout by for each retry attempt.
            Minimum value: 0.1
            Maximum value: 1.0
            Recommended range: 0.5-0.9
            Examples: 0.8, 0.5
            Note: Only used when use_per_attempt_timeout=True. 0.8 means retry with
            80% of the original timeout.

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

    max_retries: int = field(default=3)
    retry_statuses: List[int] = field(default_factory=lambda: [429, 500, 502, 503, 504])
    retry_methods: List[str] = field(default_factory=lambda: ["GET", "HEAD", "OPTIONS"])
    retry_exceptions: List[Type[Exception]] = field(
        default_factory=list
    )  # Will be populated with HttpConnectionError, RequestTimeoutError in client.py
    backoff_factor: float = field(default=0.3)
    max_backoff: float = field(default=60.0)
    jitter_ratio: float = field(default=0.1)
    respect_retry_after_header: bool = field(default=True)
    use_per_attempt_timeout: bool = field(default=True)
    per_attempt_timeout_factor: float = field(default=0.8)

    def __post_init__(self):
        """Validate configuration values after initialization."""
        # Validate minimum values
        if self.max_retries < 0:
            raise ValueError(
                f"max_retries must be non-negative, got {self.max_retries}"
            )

        if self.backoff_factor < 0:
            raise ValueError(
                f"backoff_factor must be non-negative, got {self.backoff_factor}"
            )

        if self.max_backoff < 0:
            raise ValueError(
                f"max_backoff must be non-negative, got {self.max_backoff}"
            )

        if self.jitter_ratio < 0 or self.jitter_ratio > 1.0:
            raise ValueError(
                f"jitter_ratio must be between 0 and 1.0, got {self.jitter_ratio}"
            )

        if (
            self.per_attempt_timeout_factor <= 0
            or self.per_attempt_timeout_factor > 1.0
        ):
            raise ValueError(
                f"per_attempt_timeout_factor must be greater than 0 and at most 1.0, got {self.per_attempt_timeout_factor}"
            )

        # Validate retry status codes
        if self.retry_statuses:
            for status in self.retry_statuses:
                if status < 100 or status > 599:
                    raise ValueError(
                        f"Invalid HTTP status code: {status}. Must be between 100-599."
                    )

        # Standardize method names to uppercase
        self.retry_methods = [method.upper() for method in self.retry_methods]

        # Validate HTTP methods
        valid_methods = {
            "GET",
            "HEAD",
            "POST",
            "PUT",
            "DELETE",
            "CONNECT",
            "OPTIONS",
            "TRACE",
            "PATCH",
        }
        for method in self.retry_methods:
            if method not in valid_methods:
                raise ValueError(
                    f"Invalid HTTP method: {method}. Must be one of {', '.join(valid_methods)}."
                )


@dataclass
class RedisCacheOptions:
    """
    Configuration options for Redis cache backend.

    This class defines all the parameters needed to configure a Redis cache backend,
    including connection settings, pool configuration, and cache-specific options.

    Attributes:
        backend_type: Identifies this as a Redis backend (used for discrimination).
            Always set to "redis".

        host: Redis server hostname or IP address.
            Default: "localhost"
            Recommended values: "localhost" for development, specific hostname or IP for production
            Examples: "localhost", "redis.example.com", "10.0.0.1"
            Note: Hostname or IP address of the Redis server. Use localhost for development,
            a specific hostname or IP for production.

        port: Redis server port.
            Default: 6379
            Range: 1-65535
            Recommended values: 6379
            Examples: 6379, 6380
            Note: The standard Redis port is 6379. Only change if your Redis instance
            uses a non-standard port.

        db: Redis database number to use.
            Default: 0
            Range: 0-15 (default Redis config has 16 databases)
            Examples: 0, 1, 2
            Note: Redis supports multiple logical databases (0-15 by default).
            Use different DBs to isolate data for different applications.

        password: Optional password for Redis authentication.
            Default: None
            Note: Required if Redis server has authentication enabled. Should be stored
            securely, not hardcoded.

        key_prefix: Prefix added to all cache keys to avoid collisions.
            Default: "rehttpx_cache:"
            Examples: "rehttpx_cache:", "api_cache:", "app1:"
            Note: Used to namespace keys and avoid collisions when sharing a Redis instance.
            Should be unique per application.

        connection_timeout: Timeout for connecting to Redis.
            Default: 2.0
            Minimum value: 0.1
            Recommended range: 1.0-10.0
            Examples: 2.0, 5.0, 10.0
            Note: How long to wait when establishing a connection to Redis before giving up.

        socket_keepalive: Whether to use socket keepalive.
            Default: True
            Examples: True, False
            Note: Keeps connections alive to prevent them from being closed by network devices.
            Recommended for production environments.

        default_ttl: Default time-to-live for cached items.
            Default: 300
            Minimum value: 0
            Recommended range: 60-3600
            Examples: 300, 600, 3600
            Note: How long items remain in cache by default. 0 means no expiration.
            Set based on how frequently your data changes.

        use_connection_pool: Whether to use a connection pool.
            Default: True
            Examples: True, False
            Note: Pools reuse connections to improve performance. Almost always should be
            True except for very simple use cases.

        max_connections: Maximum number of connections in the pool.
            Default: 10
            Minimum value: 1
            Recommended range: 5-50
            Examples: 10, 20, 50
            Note: Higher values allow more concurrent Redis operations but consume more resources.
            Scale with your application concurrency.

        min_connections: Minimum number of connections to maintain in the pool.
            Default: 1
            Minimum value: 0
            Recommended range: 1-10
            Examples: 1, 5
            Note: Pre-establishes connections for better initial performance.
            Should be less than max_connections.

        max_connection_age: Maximum age of connections before recycling.
            Default: None
            Minimum value: 60 (if set)
            Recommended range: 600-3600
            Examples: 600, 1800, 3600
            Note: Recycles connections periodically to prevent issues with stale connections.
            None means no recycling.

        retry_on_timeout: Whether to retry operations when a timeout occurs.
            Default: True
            Examples: True, False
            Note: Automatically retry Redis operations that timeout. Recommended for better resilience.

        reconnect_attempts: Maximum number of reconnection attempts.
            Default: 3
            Minimum value: 0
            Recommended range: 2-5
            Examples: 3, 5, 10
            Note: How many times to try reconnecting before giving up. 0 means no retries.

        reconnect_delay: Delay between reconnection attempts in seconds.
            Default: 1.0
            Minimum value: 0
            Recommended range: 0.5-5.0
            Examples: 1.0, 2.0, 5.0
            Note: How long to wait between reconnection attempts. Higher values reduce
            server load during outages.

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

    backend_type: Literal["redis"] = field(default="redis")
    host: str = field(default="localhost")
    port: int = field(default=6379)
    db: int = field(default=0)
    password: Optional[SecretStr] = field(default=None)
    key_prefix: str = field(default="rehttpx_cache:")
    connection_timeout: float = field(default=2.0)
    socket_keepalive: bool = field(default=True)
    default_ttl: int = field(default=300)
    use_connection_pool: bool = field(default=True)
    max_connections: int = field(default=10)
    min_connections: int = field(default=1)
    max_connection_age: Optional[int] = field(default=None)
    retry_on_timeout: bool = field(default=True)
    reconnect_attempts: int = field(default=3)
    reconnect_delay: float = field(default=1.0)

    def __post_init__(self):
        """Validate configuration values after initialization."""
        # Validate host
        if not self.host:
            raise ValueError("Redis host cannot be empty")
        if self.host.startswith("redis://") or self.host.startswith("rediss://"):
            raise ValueError(
                "Host should be a hostname or IP address without protocol prefix. "
                "Found URL-style value with redis:// prefix."
            )

        # Validate port
        if self.port < 1 or self.port > 65535:
            raise ValueError(f"Port must be between 1 and 65535, got {self.port}")

        # Validate db
        if self.db < 0 or self.db > 15:
            raise ValueError(
                f"Redis database number must be between 0 and 15, got {self.db}"
            )

        # Validate key_prefix
        if not self.key_prefix:
            self.key_prefix = "rehttpx_cache:"  # Default if empty

        # Ensure the prefix ends with a delimiter
        common_delimiters = [":", "-", "_", "."]
        if not any(self.key_prefix.endswith(d) for d in common_delimiters):
            # Add a colon if no delimiter is present
            self.key_prefix = f"{self.key_prefix}:"

        # Validate connection_timeout
        if self.connection_timeout < 0.1:
            raise ValueError(
                f"Connection timeout must be at least 0.1 seconds, got {self.connection_timeout}"
            )

        # Validate default_ttl
        if self.default_ttl < 0:
            raise ValueError(
                f"Default TTL must be non-negative, got {self.default_ttl}"
            )

        # Validate connection pool settings
        if self.max_connections < 1:
            raise ValueError(
                f"Maximum connections must be at least 1, got {self.max_connections}"
            )

        if self.min_connections < 0:
            raise ValueError(
                f"Minimum connections must be non-negative, got {self.min_connections}"
            )

        if self.min_connections > self.max_connections:
            raise ValueError(
                f"Minimum connections ({self.min_connections}) cannot be greater than "
                f"maximum connections ({self.max_connections})"
            )

        # Validate max_connection_age
        if self.max_connection_age is not None and self.max_connection_age < 60:
            raise ValueError(
                f"Maximum connection age must be at least 60 seconds, got {self.max_connection_age}"
            )

        # Validate reconnection settings
        if self.reconnect_attempts < 0:
            raise ValueError(
                f"Reconnect attempts must be non-negative, got {self.reconnect_attempts}"
            )

        if self.reconnect_delay < 0:
            raise ValueError(
                f"Reconnect delay must be non-negative, got {self.reconnect_delay}"
            )


@dataclass
class MemoryCacheOptions:
    """
    Configuration options for in-memory cache backend.

    This class configures the in-memory cache backend, which stores responses in the
    application's memory. It's simpler than Redis but doesn't persist between restarts
    and isn't shared between multiple instances.

    Attributes:
        backend_type: Identifies this as a memory backend (used for discrimination).
            Always set to "memory".

        max_size: Maximum number of items to store in the cache.
            Default: 100
            Minimum value: 0
            Recommended range: 50-1000
            Examples: 100, 500, 1000
            Note: Controls memory usage. 0 means unlimited (not recommended). Size should be
            based on your application's memory constraints and cache hit/miss patterns.

        default_ttl: Default time-to-live for cached items in seconds.
            Default: 300
            Minimum value: 0
            Recommended range: 60-3600
            Examples: 300, 600, 3600
            Note: How long items remain in cache by default. 0 means no expiration.
            Set based on how frequently your data changes.

        use_weak_references: Whether to use weak references to allow garbage collection.
            Default: False
            Examples: False, True
            Note: When True, allows Python to reclaim memory if objects are only referenced
            in the cache. Useful for memory-sensitive applications, but may cause unexpected
            cache misses.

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

    backend_type: Literal["memory"] = field(default="memory")
    max_size: int = field(default=100)
    default_ttl: int = field(default=300)
    use_weak_references: bool = field(default=False)

    def __post_init__(self):
        """Validate configuration values after initialization."""
        # Validate max_size
        if self.max_size < 0:
            raise ValueError(f"max_size must be non-negative, got {self.max_size}")

        # Validate default_ttl
        if self.default_ttl < 0:
            raise ValueError(
                f"default_ttl must be non-negative, got {self.default_ttl}"
            )


CacheBackend = RedisCacheOptions | MemoryCacheOptions
CacheBackendType = Literal["redis", "memory"]


@dataclass
class CacheConfig:
    """
    Configuration for response caching.

    This class configures the caching middleware, which can store and retrieve HTTP responses
    to improve performance and reduce load on backend services. It supports different cache
    backends like in-memory and Redis.

    Attributes:
        enabled: Whether caching is enabled.
            Default: True
            Examples: True, False
            Note: Master switch for the caching system. Set to False to completely disable caching.

        default_ttl: Default time-to-live for cached responses in seconds.
            Default: 300
            Minimum value: 0
            Recommended range: 60-3600
            Examples: 300, 600, 3600
            Note: How long responses remain in cache by default. Overridden by Cache-Control
            headers if respect_cache_control_headers=True.

        backend: The cache backend configuration (Redis or memory).
            Default: None
            Note: If None, caching will be disabled even if enabled=True. Choose MemoryCacheOptions
            for simplicity or RedisCacheOptions for persistence and sharing.

        excluded_paths: URL paths that should not be cached.
            Default: []
            Examples: ["/auth/*", "/users/*/private", "/dynamic/**"]
            Note: Glob patterns for paths that should never be cached. Typically includes
            authentication endpoints, user-specific data, and dynamic content.

        respect_cache_control_headers: Whether to respect Cache-Control headers.
            Default: True
            Examples: True, False
            Note: When True, HTTP Cache-Control headers from the server take precedence over
            default_ttl. Set to False to ignore these headers.

        key_builder: Optional custom function to generate cache keys.
            Default: None
            Note: Function that takes a Request object and returns a string cache key.
            Use to customize how cache keys are generated.

        use_compression: Whether to compress cached responses.
            Default: False
            Examples: False, True
            Note: When True, cached responses are compressed using zlib to reduce memory/storage
            usage. Adds slight CPU overhead.

        compression_level: Compression level (1-9, higher is more compression but slower).
            Default: 6
            Range: 1-9
            Recommended range: 4-7
            Examples: 6, 1, 9
            Note: Controls the zlib compression level. 1 is fastest but least compression,
            9 is slowest but best compression, 6 is a good balance.

        compression_min_size: Minimum response size in bytes to apply compression.
            Default: 1024
            Minimum value: 0
            Recommended range: 512-4096
            Examples: 1024, 4096
            Note: Only responses larger than this size will be compressed. Compressing very
            small responses adds overhead without significant storage savings.

        cache_vary_headers: Whether to respect Vary headers for cache hits.
            Default: True
            Examples: True, False
            Note: When True, the Vary header in responses is used to determine cache hits.
            Set to False to ignore Vary headers (not RFC compliant but can increase cache hits).

        respect_expires_header: Whether to respect Expires header for TTL calculation.
            Default: True
            Examples: True, False
            Note: When True, the Expires header is used to determine cache TTL if no
            Cache-Control directives are present. Set to False to always use default_ttl instead.

        cache_non_success_responses: Whether to cache non-success (non-2xx) responses.
            Default: False
            Examples: False, True
            Note: When True, responses with status codes outside the 200-299 range may be cached
            if they have explicit freshness information. Use with caution as it can cache error responses.

        include_headers_in_key: Whether to include headers in the cache key.
            Default: False
            Examples: False, True
            Note: When True, request headers are included in the cache key, allowing different
            responses for different header values. Increases key specificity but reduces hit rate.

        cache_key_headers: List of specific headers to include in the cache key.
            Default: None
            Examples: ["Accept", "Accept-Language", "User-Agent"]
            Note: Only these headers will be included in the cache key when include_headers_in_key=True.
            If None, all headers are included.

        normalize_query_parameters: Whether to sort and normalize query parameters in the cache key.
            Default: True
            Examples: True, False
            Note: When True, query parameters are sorted to ensure consistent cache keys
            regardless of parameter order in the URL.

        include_scheme_authority_in_key: Whether to include scheme and authority (protocol and domain) in the cache key.
            Default: True
            Examples: True, False
            Note: When True, the full URL including protocol and domain is used in the cache key.
            When False, only the path and query are used, useful for APIs accessible via
            different domains that return the same data.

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

    enabled: bool = field(default=True)
    default_ttl: int = field(default=300)
    backend: Optional[CacheBackend] = field(default=None)
    excluded_paths: List[str] = field(default_factory=list)
    respect_cache_control_headers: bool = field(default=True)
    key_builder: Optional[Callable] = field(default=None)
    use_compression: bool = field(default=False)
    compression_level: int = field(default=6)
    compression_min_size: int = field(default=1024)
    cache_vary_headers: bool = field(default=True)
    respect_expires_header: bool = field(default=True)
    cache_non_success_responses: bool = field(default=False)
    include_headers_in_key: bool = field(default=False)
    cache_key_headers: Optional[List[str]] = field(default=None)
    normalize_query_parameters: bool = field(default=True)
    include_scheme_authority_in_key: bool = field(default=True)

    def __post_init__(self):
        """Validate configuration values after initialization."""
        # Validate default_ttl
        if self.default_ttl < 0:
            raise ValueError(
                f"default_ttl must be non-negative, got {self.default_ttl}"
            )

        # Validate compression_level
        if self.compression_level < 1 or self.compression_level > 9:
            raise ValueError(
                f"compression_level must be between 1 and 9, got {self.compression_level}"
            )

        # Validate compression_min_size
        if self.compression_min_size < 0:
            raise ValueError(
                f"compression_min_size must be non-negative, got {self.compression_min_size}"
            )

        # Process cache_key_headers
        if self.cache_key_headers is not None:
            # Convert all headers to lowercase for case-insensitive matching
            self.cache_key_headers = [h.lower() for h in self.cache_key_headers]


@dataclass
class RateLimitConfig:
    """
    Configuration for client-side rate limiting.

    This class configures the rate limit middleware, which helps prevent overwhelming
    backend services by limiting the number of requests sent in a given time period.
    Rate limiting can be applied per client instance or per host.

    Attributes:
        enabled: Whether rate limiting is enabled.
            Default: True
            Examples: True, False
            Note: Master switch for rate limiting. Set to False to disable all rate limiting.

        calls_per_second: Maximum number of requests per second.
            Default: 10.0
            Minimum value: 0.1
            Recommended range: 0.5-20.0
            Examples: 10.0, 5.0, 1.0, 0.5
            Note: Controls request rate. Values < 1 mean less than one call per second
            (e.g., 0.5 = one call every 2 seconds). Set based on API limits.

        max_burst: Maximum number of requests allowed in a burst.
            Default: 20
            Minimum value: 1
            Recommended range: 5-50
            Examples: 20, 30, 50
            Note: Allows occasional bursts above the rate limit. Higher values allow
            more bursts but may exceed API rate limits.

        scope: Whether to apply limits per client instance or per host.
            Default: "client"
            Valid values: "client", "host"
            Examples: "client", "host"
            Note: 'client' applies a single rate limit to all requests. 'host' applies
            separate limits per destination host.

        raise_on_limit: Whether to raise an exception when rate limit is exceeded instead of waiting.
            Default: False
            Examples: False, True
            Note: When True, TokenBucketError is raised immediately when rate limit is exceeded.
            When False, requests will wait until enough tokens are available.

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

    enabled: bool = field(default=True)
    calls_per_second: float = field(default=10.0)
    max_burst: int = field(default=20)
    scope: Literal["client", "host"] = field(default="client")
    raise_on_limit: bool = field(default=False)

    def __post_init__(self):
        """Validate configuration values after initialization."""
        # Validate calls_per_second
        if self.calls_per_second <= 0:
            raise ValueError(
                f"calls_per_second must be positive, got {self.calls_per_second}"
            )

        # Validate max_burst
        if self.max_burst < 1:
            raise ValueError(f"max_burst must be at least 1, got {self.max_burst}")

        # Validate scope
        if self.scope not in ["client", "host"]:
            raise ValueError(f"scope must be 'client' or 'host', got {self.scope}")


@dataclass
class CircuitBreakerConfig:
    """
    Configuration for the circuit breaker pattern.

    This class configures the circuit breaker middleware, which helps prevent cascading
    failures by temporarily stopping requests to endpoints that are experiencing problems.
    The circuit breaker has three states: closed (normal operation), open (requests blocked),
    and half-open (testing if the service has recovered).

    Attributes:
        enabled: Whether the circuit breaker is enabled.
            Default: True
            Examples: True, False
            Note: Master switch for circuit breaker. Set to False to disable circuit breaking.

        failure_threshold: Number of failures before the circuit opens.
            Default: 5
            Minimum value: 1
            Recommended range: 3-10
            Examples: 5, 10, 3
            Note: How many failures must occur before the circuit opens. Lower values make
            the breaker more sensitive.

        recovery_timeout: Time in seconds to wait before trying the service again.
            Default: 30.0
            Minimum value: 1.0
            Recommended range: 15.0-300.0
            Examples: 30.0, 60.0, 300.0
            Note: How long to wait in 'open' state before attempting recovery. Should be
            long enough for transient issues to resolve.

        half_open_attempts: Number of requests to allow during half-open state.
            Default: 3
            Minimum value: 1
            Recommended range: 1-5
            Examples: 3, 1, 5
            Note: How many test requests to allow when testing if service has recovered.
            Lower values reduce impact if still failing.

        failure_statuses: HTTP status codes to consider as failures.
            Default: [500, 502, 503, 504]
            Recommended values: [500, 502, 503, 504]
            Examples: [500, 502, 503, 504], [500, 503]
            Note: HTTP status codes that indicate server failures. Typically 5xx codes.
            4xx codes usually indicate client errors, not server issues.

        failure_exceptions: Exception types to consider as failures.
            Default: []
            Note: Exception types that indicate server failures. Typically connection or
            timeout errors.

        scope: Whether to apply the breaker per client instance or per host.
            Default: "host"
            Valid values: "client", "host"
            Examples: "host", "client"
            Note: 'client' uses a single circuit breaker for all destinations. 'host' uses
            separate circuit breakers per host.

        excluded_paths: URL paths that should not trigger the circuit breaker.
            Default: []
            Examples: ["/health", "/status", "/metrics"]
            Note: Paths that should not count as failures or be blocked when circuit is open.
            Often includes monitoring endpoints.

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

    enabled: bool = field(default=True)
    failure_threshold: int = field(default=5)
    recovery_timeout: float = field(default=30.0)
    half_open_attempts: int = field(default=3)
    failure_statuses: List[int] = field(default_factory=lambda: [500, 502, 503, 504])
    failure_exceptions: List[Type[Exception]] = field(default_factory=list)
    scope: Literal["client", "host"] = field(default="host")
    excluded_paths: List[str] = field(default_factory=list)

    def __post_init__(self):
        """Validate configuration values after initialization."""
        # Validate failure_threshold
        if self.failure_threshold < 1:
            raise ValueError(
                f"failure_threshold must be at least 1, got {self.failure_threshold}"
            )

        # Validate recovery_timeout
        if self.recovery_timeout <= 0:
            raise ValueError(
                f"recovery_timeout must be positive, got {self.recovery_timeout}"
            )

        # Validate half_open_attempts
        if self.half_open_attempts < 1:
            raise ValueError(
                f"half_open_attempts must be at least 1, got {self.half_open_attempts}"
            )

        # Validate scope
        if self.scope not in ["client", "host"]:
            raise ValueError(f"scope must be 'client' or 'host', got {self.scope}")

        # Validate failure_statuses
        if self.failure_statuses:
            for status in self.failure_statuses:
                if status < 100 or status > 599:
                    raise ValueError(
                        f"Invalid HTTP status code: {status}. Must be between 100-599."
                    )


@dataclass
class TLSConfig:
    """
    Configuration for TLS/SSL security settings.

    This class configures how TLS/SSL connections are established and validated,
    allowing fine-grained control over security settings, certificate verification,
    and custom certificate authorities.

    Attributes:
        verify: Whether to verify server certificates (True, False, or path to CA bundle).
            Default: True
            Examples: True, False, "/path/to/ca-bundle.pem"
            Note: True uses system CA certificates, False disables verification (insecure),
            or specify a path to a CA bundle file.

        cert: Client certificate for mutual TLS (path to cert file or tuple of cert and key paths).
            Default: None
            Examples: "/path/to/client.pem", ("/path/to/client.crt", "/path/to/client.key")
            Note: Used for mutual TLS authentication. Can be a path to a certificate file,
            or a tuple of (cert, key) paths.

        trust_env: Whether to trust environment variables for SSL configuration.
            Default: True
            Examples: True, False
            Note: When True, respects SSL_CERT_FILE, SSL_CERT_DIR and other environment
            variables for SSL configuration.

        ssl_context: Optional preconfigured SSLContext instance to use.
            Default: None
            Note: Advanced usage only. Allows complete control over SSL configuration
            using a pre-configured ssl.SSLContext.

        http2_upgrade: Whether to attempt HTTP/2 upgrade on TLS connections.
            Default: None
            Examples: True, False
            Note: When True, attempts HTTP/2 upgrade over TLS. When None, follows the
            http2 setting in ConnectionConfig.

        ca_certs: List of CA certificates to use for verification.
            Default: []
            Examples: ["/path/to/ca1.pem", "/path/to/ca2.pem"]
            Note: Additional CA certificates to use for verification. Useful for adding
            custom CAs without replacing the system bundle.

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

    verify: Union[bool, str] = field(default=True)
    cert: Optional[Union[str, Tuple[str, str]]] = field(default=None)
    trust_env: bool = field(default=True)
    ssl_context: Optional[Any] = field(default=None)
    http2_upgrade: Optional[bool] = field(default=None)
    ca_certs: List[str] = field(default_factory=list)

    def __post_init__(self):
        """Validate configuration values after initialization."""
        # Validate verify
        if isinstance(self.verify, str) and not self.verify:
            # Empty string is not valid
            raise ValueError(
                "Empty string is not a valid value for 'verify'. "
                "Use True for system CA bundle, False to disable verification, "
                "or a path to a CA bundle file."
            )

        # Validate cert format
        if self.cert is not None:
            if not isinstance(self.cert, (str, tuple)):
                raise ValueError(
                    f"Invalid cert value: {self.cert}. Must be a string path or tuple of (cert_path, key_path)."
                )
            elif isinstance(self.cert, tuple) and len(self.cert) != 2:
                raise ValueError(
                    f"Invalid cert tuple: {self.cert}. Must be a tuple of (cert_path, key_path)."
                )


@dataclass
class ProxyConfig:
    """
    Configuration for HTTP proxies.

    This class configures proxies for HTTP requests, allowing traffic to be routed through
    intermediate servers. Proxies can be used for various purposes including security,
    caching, accessing restricted resources, or anonymizing requests.

    Attributes:
        url: The URL of the proxy server (e.g. "http://proxy.example.com:8080").
            Default: None
            Examples: "http://proxy.example.com:8080", "socks5://proxy.example.com:1080"
            Note: Can be HTTP, HTTPS, or SOCKS5 proxy. If None, no proxy will be used
            unless trust_env=True.

        headers: Optional headers to send to the proxy server for authentication.
            Default: None
            Examples: {"Proxy-Authorization": "Basic dXNlcjpwYXNz"}
            Note: Commonly used for proxy authentication. Consider using environment
            variables for sensitive auth info.

        no_proxy: List of domains or IPs that should bypass the proxy.
            Default: []
            Examples: ["localhost", "127.0.0.1", ".internal.domain", "192.168.0.0/16"]
            Note: Supports domain names, IP addresses, and CIDR notation. Domains with
            leading dot match subdomains.

        trust_env: Whether to trust environment variables for proxy configuration.
            Default: False
            Examples: False, True
            Note: When True, uses HTTP_PROXY, HTTPS_PROXY, and NO_PROXY environment
            variables if set. Default is False for security in shared environments.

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

    url: Optional[HttpUrl] = field(default=None)
    headers: Optional[Dict[str, str]] = field(default=None)
    no_proxy: List[str] = field(default_factory=list)
    trust_env: bool = field(default=False)


@dataclass
class ConnectionConfig:
    """
    Configuration for connection pooling and limits.

    This class configures the connection pooling behavior, controlling how connections
    are established, reused, and managed. Connection pooling can significantly improve
    performance by reusing existing connections instead of creating new ones for each request.

    Attributes:
        max_connections: Maximum number of connections allowed across all hosts.
            Default: 100
            Minimum value: 1
            Recommended range: 50-200
            Examples: 100, 200, 50
            Note: Controls total number of connections the client can make. Higher values
            allow more concurrent requests but consume more resources.

        max_keepalive_connections: Maximum number of idle connections to keep in the pool.
            Default: 20
            Minimum value: 0
            Recommended range: 10-100
            Examples: 20, 50, 10
            Note: Controls how many idle connections to maintain. Higher values improve
            performance for bursty workloads but consume more resources.

        keepalive_expiry: Time in seconds to keep idle connections before closing them.
            Default: 300.0
            Minimum value: 0.0
            Recommended range: 60.0-600.0
            Examples: 300.0, 600.0, 60.0
            Note: How long to keep idle connections in the pool. Longer values reduce
            connection overhead but may waste resources on unused connections.

        max_connections_per_host: Maximum number of connections per host.
            Default: 10
            Minimum value: 1
            Recommended range: 5-20
            Examples: 10, 20, 5
            Note: Limits connections to any single host. Prevents overwhelming any individual server.

        http1_max_connections_per_host: Maximum HTTP/1.1 connections per host.
            Default: None
            Minimum value: 1
            Recommended range: 5-20
            Examples: 10, 20, 5
            Note: Specific limit for HTTP/1.1 connections per host. If None, uses max_connections_per_host.

        http2_max_connections_per_host: Maximum HTTP/2 streams per connection per host.
            Default: None
            Minimum value: 1
            Recommended range: 50-200
            Examples: 100, 50, 200
            Note: Controls maximum concurrent streams per HTTP/2 connection. Higher values
            allow more concurrent requests over a single connection.

        http2: Whether to enable HTTP/2 support.
            Default: False
            Examples: True, False
            Note: Enables HTTP/2 protocol support. HTTP/2 allows multiplexing multiple
            requests over a single connection, improving performance. Requires installing
            httpx with the [http2] extra.

        local_address: Optional local address to bind connections to.
            Default: None
            Examples: "192.168.1.10", "10.0.0.5"
            Note: Bind connections to a specific local IP address. Useful for multi-homed
            hosts or specific routing requirements.

        uds: Optional Unix Domain Socket path to use for connections.
            Default: None
            Examples: "/var/run/api.sock", "/tmp/http.sock"
            Note: Use a Unix Domain Socket instead of TCP. Can improve performance for
            local connections. Only available on Unix-like systems.

        network_interface: Optional network interface to use for connections.
            Default: None
            Examples: "eth0", "wlan0"
            Note: Use a specific network interface for connections. Useful for routing
            through specific interfaces on multi-homed hosts.

        retries: Number of times to retry connection establishment.
            Default: 2
            Minimum value: 0
            Recommended range: 1-5
            Examples: 2, 3, 5
            Note: How many times to retry establishing a connection before giving up.
            Only affects initial connection, not request retries.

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

    max_connections: int = field(default=100)
    max_keepalive_connections: int = field(default=20)
    keepalive_expiry: float = field(default=300.0)
    max_connections_per_host: Optional[int] = field(default=10)
    http1_max_connections_per_host: Optional[int] = field(default=None)
    http2_max_connections_per_host: Optional[int] = field(default=None)
    http2: bool = field(default=False)
    local_address: Optional[str] = field(default=None)
    uds: Optional[str] = field(default=None)
    network_interface: Optional[str] = field(default=None)
    retries: int = field(default=2)

    def __post_init__(self):
        """Validate configuration values after initialization."""
        # Validate max_connections
        if self.max_connections < 1:
            raise ValueError(
                f"max_connections must be at least 1, got {self.max_connections}"
            )

        # Validate max_keepalive_connections
        if self.max_keepalive_connections < 0:
            raise ValueError(
                f"max_keepalive_connections must be non-negative, got {self.max_keepalive_connections}"
            )

        if self.max_keepalive_connections > self.max_connections:
            self.max_keepalive_connections = self.max_connections

        # Validate keepalive_expiry
        if self.keepalive_expiry < 0:
            raise ValueError(
                f"keepalive_expiry must be non-negative, got {self.keepalive_expiry}"
            )

        # Validate max_connections_per_host
        if (
            self.max_connections_per_host is not None
            and self.max_connections_per_host < 1
        ):
            raise ValueError(
                f"max_connections_per_host must be at least 1, got {self.max_connections_per_host}"
            )

        # Validate http1_max_connections_per_host
        if (
            self.http1_max_connections_per_host is not None
            and self.http1_max_connections_per_host < 1
        ):
            raise ValueError(
                f"http1_max_connections_per_host must be at least 1, got {self.http1_max_connections_per_host}"
            )

        # Validate http2_max_connections_per_host
        if (
            self.http2_max_connections_per_host is not None
            and self.http2_max_connections_per_host < 1
        ):
            raise ValueError(
                f"http2_max_connections_per_host must be at least 1, got {self.http2_max_connections_per_host}"
            )

        # Validate retries
        if self.retries < 0:
            raise ValueError(f"retries must be non-negative, got {self.retries}")


@dataclass
class MetricsConfig:
    """
    Configuration for request metrics collection.

    This class configures the metrics middleware, which collects and reports statistics
    about HTTP requests, response times, status codes, and middleware performance.
    Metrics can be used for monitoring, debugging, and performance analysis.

    Attributes:
        enabled: Whether metrics collection is enabled.
            Default: True
            Examples: True, False
            Note: Master switch for metrics collection. Set to False to disable all metrics.

        collect_timings: Whether to collect timing information.
            Default: True
            Examples: True, False
            Note: Track request duration and other timing metrics. Minimal performance impact.

        collect_status_codes: Whether to track status code frequencies.
            Default: True
            Examples: True, False
            Note: Track frequency of different HTTP status codes. Helps identify API issues.

        collect_middleware_stats: Whether to track middleware performance.
            Default: True
            Examples: True, False
            Note: Track timing and performance of each middleware component. Slightly higher
            overhead but useful for debugging.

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

    enabled: bool = field(default=True)
    collect_timings: bool = field(default=True)
    collect_status_codes: bool = field(default=True)
    collect_middleware_stats: bool = field(default=True)


@dataclass
class ClientConfig:
    """
    Main configuration for the Client.

    This is the main configuration class that brings together all the configuration
    options for the Client. It includes settings for the client itself as well
    as configurations for all middleware components.

    Attributes:
        base_url: Base URL for all requests.
            Examples: "https://api.example.com/v1/", "https://production.api.com/"
            Note: All relative URLs will be resolved against this base URL. Should include
            the scheme, host, and base path.

        timeout: Global timeout settings (float seconds or TimeoutConfig).
            Default: TimeoutConfig()
            Examples: 30.0, TimeoutConfig(connect=5.0, read=30.0, total=60.0)
            Note: Controls request timeouts. Can be a simple float (seconds) or detailed TimeoutConfig.

        default_headers: Headers to include in all requests.
            Default: {"User-Agent": "rehttpx/1.0", "Accept": "application/json"}
            Examples: {"User-Agent": "MyApp/1.0", "Accept": "application/json"}
            Note: Headers sent with every request. Common headers include User-Agent, Accept, Content-Type.

        raise_for_status: Whether to raise exceptions for HTTP errors.
            Default: True
            Examples: True, False
            Note: When True, HTTP status errors raise exceptions immediately. When False,
            errors are returned in the Result object.

        retry: Configuration for retry middleware.
            Default: RetryConfig()
            Note: Controls automatic retry behavior. Set to None to disable retries completely.

        cache: Configuration for cache middleware.
            Default: CacheConfig(backend=MemoryCacheOptions())
            Note: Controls response caching behavior. A memory cache is used by default.
            Set to None to disable caching completely.

        auth: Authentication handler for all requests.
            Default: None
            Note: Global authentication handler. Use httpx.BasicAuth, httpx.DigestAuth,
            or custom auth classes.

        rate_limit: Configuration for rate limiting middleware.
            Default: RateLimitConfig()
            Note: Controls client-side rate limiting. Set to None to disable rate limiting completely.

        circuit_breaker: Configuration for circuit breaker middleware.
            Default: CircuitBreakerConfig()
            Note: Controls circuit breaker behavior. Set to None to disable circuit breaking completely.

        metrics: Configuration for metrics collection.
            Default: MetricsConfig()
            Note: Controls metrics collection. Cannot be disabled completely, but can be
            turned off via metrics.enabled=False.

        follow_redirects: Whether to automatically follow redirects.
            Default: True
            Examples: True, False
            Note: When True, redirects (301, 302, etc.) are followed automatically.
            When False, redirect responses are returned as-is.

        max_redirects: Maximum number of redirects to follow.
            Default: 10
            Minimum value: 1
            Recommended range: 5-20
            Examples: 10, 5, 20
            Note: Limits redirect chains to prevent infinite redirect loops. Only relevant
            when follow_redirects=True.

        connection: Configuration for connection pooling and limits.
            Default: ConnectionConfig()
            Note: Controls how connections are established, reused, and managed. Important
            for performance optimization.

        proxy: Configuration for HTTP proxies.
            Default: None
            Note: Controls proxy settings. Set to None to disable proxy usage completely
            (ignoring environment variables).

        tls: Configuration for TLS/SSL security settings.
            Default: TLSConfig()
            Note: Controls TLS/SSL certificate verification, client certificates, and security settings.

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

    base_url: HttpUrl
    timeout: Union[float, TimeoutConfig] = field(default_factory=TimeoutConfig)
    default_headers: Optional[Dict[str, str]] = field(
        default_factory=lambda: {
            "User-Agent": "rehttpx/1.0",
            "Accept": "application/json",
        }
    )
    raise_for_status: bool = field(default=True)
    retry: Optional[RetryConfig] = field(default_factory=RetryConfig)
    cache: Optional[CacheConfig] = field(
        default_factory=lambda: CacheConfig(backend=MemoryCacheOptions())
    )
    auth: Optional[httpx.Auth] = field(default=None)
    rate_limit: Optional[RateLimitConfig] = field(default_factory=RateLimitConfig)
    circuit_breaker: Optional[CircuitBreakerConfig] = field(
        default_factory=CircuitBreakerConfig
    )
    metrics: MetricsConfig = field(default_factory=MetricsConfig)
    follow_redirects: bool = field(default=True)
    max_redirects: int = field(default=10)
    connection: ConnectionConfig = field(default_factory=ConnectionConfig)
    proxy: Optional[ProxyConfig] = field(default=None)
    tls: Optional[TLSConfig] = field(default_factory=TLSConfig)

    def __post_init__(self):
        """Validate and normalize configuration values after initialization."""
        # Validate base_url
        if isinstance(self.base_url, HttpUrl):
            self.base_url = str(self.base_url)
        elif isinstance(self.base_url, str):
            try:
                # Ensure it's a valid URL and add a trailing slash if missing
                parsed = HttpUrl(self.base_url)
                self.base_url = (
                    str(parsed) if str(parsed).endswith("/") else str(parsed) + "/"
                )
            except ValidationError as e:
                raise ValueError(f"Invalid base_url: {self.base_url}") from e
        else:
            raise ValueError(f"Invalid type for base_url: {type(self.base_url)}")

        # Validate timeout
        if isinstance(self.timeout, (int, float)):
            if self.timeout <= 0:
                raise ValueError("Timeout must be positive")
            self.timeout = float(self.timeout)
        elif isinstance(self.timeout, dict):
            self.timeout = TimeoutConfig(**self.timeout)
        elif not isinstance(self.timeout, TimeoutConfig):
            raise ValueError("Invalid timeout configuration")

        # Validate max_redirects
        if self.max_redirects < 1:
            raise ValueError(
                f"max_redirects must be at least 1, got {self.max_redirects}"
            )
