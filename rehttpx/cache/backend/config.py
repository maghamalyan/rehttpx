from dataclasses import dataclass, field
from typing import Optional

from pydantic import SecretStr


@dataclass
class RedisCacheBackendConfig:
    """
    Configuration options for Redis cache backend.

    This class defines all the parameters needed to configure a Redis cache backend,
    including connection settings, pool configuration, and cache-specific options.

    Attributes:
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
class MemoryCacheBackendConfig:
    """
    Configuration options for in-memory cache backend.

    This class configures the in-memory cache backend, which stores responses in the
    application's memory. It's simpler than Redis but doesn't persist between restarts
    and isn't shared between multiple instances.

    Attributes:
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

    max_size: int = field(default=100)
    default_ttl: int = field(default=300)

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
