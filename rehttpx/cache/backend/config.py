from dataclasses import dataclass, field
from typing import Optional, Any

from pydantic import SecretStr


@dataclass
class RedisConnectionConfig:
    """
    Configuration options for Redis connection.

    This class defines the standard Redis connection parameters that can be directly
    passed to a Redis client instance.

    Attributes:
        host: Redis server hostname or IP address.
            Default: "localhost"
            Recommended values: "localhost" for development, specific hostname or IP for production
            Examples: "localhost", "redis.example.com", "10.0.0.1"

        port: Redis server port.
            Default: 6379
            Range: 1-65535
            Examples: 6379, 6380

        db: Redis database number to use.
            Default: 0
            Range: 0-15 (default Redis config has 16 databases)
            Examples: 0, 1, 2

        password: Optional password for Redis authentication.
            Default: None

        socket_connect_timeout: Timeout for connecting to Redis.
            Default: 2.0
            Minimum value: 0.1
            Recommended range: 1.0-10.0
            Examples: 2.0, 5.0, 10.0

        socket_keepalive: Whether to use socket keepalive.
            Default: True
            Examples: True, False

        max_connections: Maximum number of connections in the pool.
            Default: 10
            Minimum value: 1
            Recommended range: 5-50
            Examples: 10, 20, 50
    """

    host: str = field(default="localhost")
    port: int = field(default=6379)
    db: int = field(default=0)
    password: Optional[SecretStr] = field(default=None)
    socket_connect_timeout: float = field(default=2.0)
    socket_keepalive: bool = field(default=True)
    max_connections: int = field(default=10)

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

        # Validate connection settings
        if self.max_connections < 1:
            raise ValueError(
                f"Maximum connections must be at least 1, got {self.max_connections}"
            )


@dataclass
class RedisCacheBackendConfig:
    """
    Configuration options for Redis cache backend.

    This class defines all the parameters needed to configure a Redis cache backend,
    including connection settings or a Redis client instance, and cache-specific options.

    Attributes:
        connection: Redis connection configuration or a pre-existing Redis client instance.
            This can be either:
            - A RedisConnectionConfig object with connection settings
            - A pre-configured redis.asyncio.Redis client instance
            Default: A default RedisConnectionConfig instance

        key_prefix: Prefix added to all cache keys to avoid collisions.
            Default: "rehttpx_cache:"
            Examples: "rehttpx_cache:", "api_cache:", "app1:"
            Used to namespace keys and avoid collisions when sharing a Redis instance.

        default_ttl: Default time-to-live for cached items.
            Default: 300
            Minimum value: 0
            Recommended range: 60-3600
            Examples: 300, 600, 3600

        retry_on_timeout: Whether to retry operations when a timeout occurs.
            Default: True
            Examples: True, False

        reconnect_attempts: Maximum number of reconnection attempts.
            Default: 3
            Minimum value: 0
            Recommended range: 2-5
            Examples: 3, 5, 10

        reconnect_delay: Delay between reconnection attempts in seconds.
            Default: 1.0
            Minimum value: 0
            Recommended range: 0.5-5.0
            Examples: 1.0, 2.0, 5.0

    Examples:
        Basic Redis cache configuration with local server:
        ```python
        redis_config = RedisCacheBackendConfig()  # Local Redis on default port
        ```

        Using a custom connection configuration:
        ```python
        from pydantic import SecretStr

        connection_config = RedisConnectionConfig(
            host="redis.example.com",
            port=6379,
            db=2,
            password=SecretStr("password123"),
        )

        redis_config = RedisCacheBackendConfig(
            connection=connection_config,
            key_prefix="api_client:",
            default_ttl=600
        )
        ```

        Using a pre-configured Redis client:
        ```python
        import redis.asyncio as redis

        # Create custom Redis client
        redis_client = redis.Redis(host="redis.example.com", port=6379, db=3)

        redis_config = RedisCacheBackendConfig(
            connection=redis_client,
            key_prefix="custom_app:",
            default_ttl=3600
        )
        ```
    """

    connection: Any | RedisConnectionConfig = field(
        default_factory=RedisConnectionConfig
    )
    key_prefix: str = field(default="rehttpx_cache:")
    default_ttl: int = field(default=300)
    retry_on_timeout: bool = field(default=True)
    reconnect_attempts: int = field(default=3)
    reconnect_delay: float = field(default=1.0)

    def __post_init__(self):
        """Validate configuration values after initialization."""
        from redis.asyncio import Redis

        # Validate connection
        if not isinstance(self.connection, RedisConnectionConfig) and not isinstance(
            self.connection, Redis
        ):
            raise TypeError(
                "connection must be either a RedisConnectionConfig or a Redis client instance"
            )

        # Validate key_prefix
        if not self.key_prefix:
            self.key_prefix = "rehttpx_cache:"  # Default if empty

        # Validate default_ttl
        if self.default_ttl < 0:
            raise ValueError(
                f"Default TTL must be non-negative, got {self.default_ttl}"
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


CacheBackendConfig = RedisCacheBackendConfig | MemoryCacheBackendConfig
