"""
Redis-based cache backend implementation.

This module provides :class:`RedisCacheBackend`, a distributed cache that
persists items in a *Redis* server allowing multiple application instances
to share the same cache.  Key capabilities include lazy connection
establishment, connection pooling, per-item TTL, and automatic
reconnection.

Quick start
-----------
Via backend factory::

    >>> from rehttpx.cache.backend import RedisCacheBackendConfig
    >>> from rehttpx.cache.backend.factory import from_config
    >>> cfg = RedisCacheBackendConfig(key_prefix="rehttpx:")
    >>> backend = from_config(cfg)
    >>> await backend.initialize()

Integrate directly with :class:`rehttpx.ReClient`::

    >>> from rehttpx import ReClient
    >>> from rehttpx.cache import CacheConfig
    >>> from rehttpx.cache.backend import RedisCacheBackendConfig
    >>> from rehttpx.cache.backend.redis import RedisCacheBackend
    >>> backend = RedisCacheBackend(RedisCacheBackendConfig())
    >>> client = ReClient(cache=CacheConfig(backend=backend))

Security considerations
~~~~~~~~~~~~~~~~~~~~~~
• Enable TLS on your Redis deployment (or use *rediss://*) to protect
  in-transit data which may contain sensitive request/response payloads.
• Use a strong password or authentication mechanism; the password should be
  wrapped in :class:`rehttpx.util.secret.Secret` inside
  :class:`RedisConnectionConfig`.
"""

from rehttpx.logging import get_logger
from typing import Any, Optional
import asyncio
import redis.asyncio as redis
from redis.asyncio.retry import Retry
from redis.asyncio.connection import ConnectionPool
from redis.backoff import EqualJitterBackoff

from .config import RedisCacheBackendConfig
from .interface import CacheBackend

logger = get_logger(__name__)


class RedisCacheBackend(CacheBackend):
    """Redis-based cache implementation with TTL support and connection pooling.

    This backend connects lazily; the first cache operation triggers
    establishment of a connection or retrieval from an internal pool.  A
    jittered back-off retry strategy mitigates *Redis* outages without
    blocking the event loop for extended periods.

    Performance tips
    ----------------
    • Increase ``max_connections`` in
      :class:`~rehttpx.cache.backend.config.RedisConnectionConfig` under high
      concurrency.
    • Prefer small ``key_prefix`` values to reduce memory overhead.
    • Use *binary* responses by keeping ``decode_responses`` to *False* (the
      default).
    """

    def __init__(
        self,
        config: Optional[RedisCacheBackendConfig] = None,
    ):
        """Initialize the Redis cache backend with configuration.

        Args:
            config: Configuration options for the Redis cache including:
                   - connection: Either a RedisConnectionConfig object or a Redis client instance
                   - key_prefix: Prefix for all cache keys
                   - default_ttl: Default time-to-live in seconds
                   - retry_on_timeout: Whether to retry operations when a timeout occurs
                   - reconnect_attempts: Maximum number of reconnection attempts
                   - reconnect_delay: Delay between reconnection attempts in seconds
        """
        if not config:
            config = RedisCacheBackendConfig()
        self._config = config
        self._default_ttl = config.default_ttl
        self._key_prefix = config.key_prefix
        self._redis: Optional[redis.Redis]

        if isinstance(config.connection, redis.Redis):
            self._redis = config.connection
        else:
            self._redis = None

        self._pool: Optional[ConnectionPool] = None
        self._retry: Optional[Retry] = None
        self._connect_lock = asyncio.Lock()
        self._reconnect_attempts = 0
        self._last_connect_error: Optional[Exception] = None

        # We'll set up connection parameters but connect lazily on first use
        if self._redis is None:
            self._setup_connection_params()

    def _setup_connection_params(self) -> None:
        """Set up connection parameters based on configuration.

        This method prepares the connection parameters for Redis, including
        setting up retry policies and connection pool options if enabled.
        """
        # Basic connection parameters
        redis_kwargs: dict[str, Any] = {}
        conn_config = self._config.connection

        # Extract connection parameters safely
        try:
            # Connection timeout
            if conn_config.socket_connect_timeout:
                redis_kwargs["socket_connect_timeout"] = (
                    conn_config.socket_connect_timeout
                )

            # Socket keepalive
            if conn_config.socket_keepalive:
                redis_kwargs["socket_keepalive"] = True

            # Retry policy
            if self._config.retry_on_timeout:
                self._retry = Retry(
                    retries=self._config.reconnect_attempts,
                    backoff=EqualJitterBackoff(base=self._config.reconnect_delay),
                )
                redis_kwargs["retry"] = self._retry

            # Common parameters regardless of whether we use pooling
            self._connection_params = {
                "host": conn_config.host,
                "port": conn_config.port,
                "db": conn_config.db,
                "password": conn_config.password.get_secret_value()
                if hasattr(conn_config, "password") and conn_config.password
                else None,
                "decode_responses": False,  # We want bytes, not strings
                **redis_kwargs,
            }

            # Create connection pool
            pool_kwargs = {
                "max_connections": conn_config.max_connections,
                "encoding": "utf-8",
            }

            # Create the connection pool
            self._pool = ConnectionPool(**self._connection_params, **pool_kwargs)  # type: ignore[arg-type]

            logger.debug(
                "Redis pool configured",
                extra={
                    "event": "redis_pool_configured",
                    "max_connections": pool_kwargs["max_connections"],
                },
            )
        except AttributeError as e:
            # Log detailed error for debugging connection issues
            logger.error(f"Error accessing connection config attribute: {e}")
            raise ConnectionError(f"Invalid Redis connection configuration: {e}") from e

    async def _ensure_connected(self) -> redis.Redis:
        """Ensure the Redis connection is established and ready.

        This method implements lazy connection initialization with proper
        concurrency handling. It will establish a connection if one does
        not already exist or return the existing connection. It also includes
        automatic reconnection logic based on the configured retry policy.

        Returns:
            An active Redis client connection.

        Raises:
            ConnectionError: If the connection cannot be established after all retry attempts.
            redis.RedisError: If a Redis-specific error occurs that cannot be handled.
        """
        # If a client is already available, return it (fast path)
        if self._redis is not None:
            return self._redis

        # Use a lock to prevent multiple concurrent connection attempts
        async with self._connect_lock:
            # Double-check if another task established the connection while waiting for the lock
            if self._redis is not None:
                return self._redis

            # If we previously hit the maximum reconnect attempts, fail immediately
            if (
                self._reconnect_attempts >= self._config.reconnect_attempts > 0
                and self._last_connect_error is not None
            ):
                logger.error(
                    f"Not attempting reconnection: maximum attempts ({self._config.reconnect_attempts}) "
                    f"already reached. Last error: {self._last_connect_error}"
                )
                raise ConnectionError(
                    f"Maximum Redis connection attempts reached: {self._reconnect_attempts}. "
                    f"Last error: {self._last_connect_error}"
                )

            # Attempt to establish a connection
            try:
                logger.debug("Attempting to connect to Redis...")

                # Create the Redis client, either with a connection pool or direct params
                if self._pool is not None:
                    self._redis = redis.Redis(connection_pool=self._pool)
                    logger.debug("Using connection pool for Redis client")
                else:
                    self._redis = redis.Redis(**self._connection_params)

                # Test the connection by pinging the server
                await self._redis.ping()

                # Connection successful - reset reconnect attempts counter
                self._reconnect_attempts = 0
                self._last_connect_error = None

                # Get connection info for logging
                host = (
                    self._connection_params.get("host", "unknown")
                    if hasattr(self, "_connection_params")
                    else "custom"
                )
                port = (
                    self._connection_params.get("port", "unknown")
                    if hasattr(self, "_connection_params")
                    else "client"
                )

                logger.info(
                    "Redis connected",
                    extra={
                        "event": "redis_connected",
                        "host": host,
                        "port": port,
                    },
                )

            except redis.RedisError as e:
                # This is a candidate for retry
                self._reconnect_attempts += 1
                self._last_connect_error = e
                logger.warning(
                    "Redis connection failed",
                    extra={
                        "event": "redis_connect_failed",
                        "attempt": self._reconnect_attempts,
                        "error": str(e),
                    },
                )

                # Reset the Redis connection for the next attempt
                if self._redis is not None:
                    try:
                        await self._redis.aclose()
                    except Exception:
                        pass  # Ignore errors during cleanup of failed connection
                    self._redis = None

                # If this is not the last attempt, wait and continue to next iteration
                if self._reconnect_attempts < self._config.reconnect_attempts > 0:
                    wait_time = self._config.reconnect_delay * (
                        2**self._reconnect_attempts
                    )  # Exponential backoff
                    logger.info(
                        "Redis operation retrying",
                        extra={
                            "event": "redis_retry",
                            "operation": "connect",
                            "wait_seconds": round(wait_time, 2),
                            "attempts_left": self._config.reconnect_attempts
                            - self._reconnect_attempts
                            - 1,
                        },
                    )
                    await asyncio.sleep(wait_time)
                else:
                    logger.warning("No more retry attempts left for connection")

            except Exception as e:
                # Handle non-Redis exceptions
                logger.error(f"Unexpected error during Redis connection: {e}")
                self._redis = None
                self._last_connect_error = e
                raise ConnectionError(
                    f"Unexpected error connecting to Redis: {e}"
                ) from e

            # Final check - this should never be None at this point if no exception was raised
            if self._redis is None:
                # This state should ideally not be reached if exceptions are handled correctly
                err_msg = (
                    "Redis connection is unexpectedly None after connection attempt."
                )
                logger.critical(err_msg)  # This is very unusual
                raise ConnectionError(err_msg)

            return self._redis

    async def _execute_with_retry(
        self, operation_name: str, operation_fn, *args, **kwargs
    ):
        """Execute a Redis operation with automatic retry.

        This is a helper method to reduce code duplication in the main CRUD methods.
        It handles automatic reconnection, exponential backoff, and proper error handling.

        Args:
            operation_name: The name of the operation (for logging)
            operation_fn: An async function that performs the Redis operation
            *args, **kwargs: Arguments to pass to the operation function

        Returns:
            The result of the operation, or None if the operation fails after all retries

        This method handles:
        - Automatic connection and reconnection
        - Exponential backoff between retry attempts
        - Proper error handling and logging
        - Connection cleanup on failure
        """
        # Setup retry parameters
        attempts_left = (
            self._config.reconnect_attempts + 1
        )  # +1 for the initial attempt
        last_error: Optional[Exception] = None
        retry_delay = self._config.reconnect_delay

        for attempt in range(attempts_left):
            try:
                # For retry attempts after the first one, force a reconnection
                if attempt > 0 and self._redis is not None:
                    logger.info(
                        "Redis operation retrying",
                        extra={
                            "event": "redis_retry",
                            "operation": operation_name,
                            "wait_seconds": round(retry_delay, 2),
                            "attempts_left": attempts_left - attempt - 1,
                        },
                    )
                    try:
                        # Force cleanup of previous connection
                        await self._redis.aclose()
                    except Exception:
                        pass  # Ignore errors during cleanup
                    self._redis = None

                # Ensure we have a connection
                client = await self._ensure_connected()

                # Execute the operation
                result = await operation_fn(client, *args, **kwargs)

                # Success! Return the result
                return result

            except redis.ConnectionError as e:
                # This is a candidate for retry
                last_error = e
                logger.warning(
                    "Redis connection error during operation",
                    extra={
                        "event": "redis_connect_error",
                        "operation": operation_name,
                        "error": str(e),
                    },
                )

                # Reset the Redis connection for the next attempt
                if self._redis is not None:
                    try:
                        await self._redis.aclose()
                    except Exception:
                        pass  # Ignore errors during cleanup of failed connection
                    self._redis = None

                # If this is not the last attempt, wait and continue to next iteration
                if attempt < attempts_left - 1:
                    wait_time = retry_delay * (2**attempt)  # Exponential backoff
                    logger.info(
                        "Redis operation retrying",
                        extra={
                            "event": "redis_retry",
                            "operation": operation_name,
                            "wait_seconds": round(wait_time, 2),
                            "attempts_left": attempts_left - attempt - 1,
                        },
                    )
                    await asyncio.sleep(wait_time)
                else:
                    logger.warning(f"No more retry attempts left for {operation_name}")

            except redis.RedisError as e:
                # Other Redis errors are not retryable
                logger.warning(
                    "Redis error during operation",
                    extra={
                        "event": "redis_error",
                        "operation": operation_name,
                        "error": str(e),
                    },
                )
                last_error = e
                break

            except Exception as e:
                # Unexpected errors
                logger.error(
                    "Unexpected error during operation",
                    extra={
                        "event": "unexpected_error",
                        "operation": operation_name,
                        "error": str(e),
                    },
                )
                last_error = e
                break

        # If we got here, all attempts failed
        logger.warning(
            f"All retry attempts failed for {operation_name}",
            extra={
                "event": "all_retries_failed",
                "operation": operation_name,
                "error": str(last_error),
            },
        )
        return None

    def _prefixed_key(self, key: str) -> str:
        """Add prefix to key to avoid collisions in shared Redis instances.

        Args:
            key: The original cache key

        Returns:
            The key with the configured prefix added
        """
        return f"{self._key_prefix}{key}"

    async def initialize(self) -> None:
        """Initialize the cache backend.

        Tests the connection to Redis to ensure it's working properly.
        This is useful for early failure detection during application startup.
        """
        try:
            # Test the connection by trying to ping the server
            redis_client = await self._ensure_connected()
            await redis_client.ping()
            logger.debug("Redis cache backend initialized successfully")
        except Exception as e:
            logger.error(f"Failed to initialize Redis cache backend: {e}")
            raise

    async def get(self, key: str) -> Optional[bytes]:
        """Retrieve an item from the Redis cache by its key.

        This method connects to Redis if necessary, applies the key prefix,
        and attempts to retrieve the value. Redis errors are caught and logged,
        returning None in case of failure. Automatic reconnection is attempted
        based on the configured retry policy.

        Args:
            key: The unique identifier for the cached item

        Returns:
            The cached value as bytes if found, None otherwise or if an error occurs
        """
        prefixed_key = self._prefixed_key(key)

        # Define the operation to execute
        async def get_operation(client, k):
            value = await client.get(k)
            return value

        # Execute the operation with automatic retry
        return await self._execute_with_retry("GET", get_operation, prefixed_key)

    async def set(self, key: str, value: bytes, ttl: Optional[int] = None) -> None:
        """Store an item in the Redis cache with an expiration time.

        This method connects to Redis if necessary, applies the key prefix,
        and stores the value with the specified TTL. Redis errors are caught
        and logged. Automatic reconnection is attempted based on the configured
        retry policy.

        Args:
            key: The unique identifier for the cached item
            value: The data to cache, as bytes
            ttl: Optional time-to-live in seconds. If None, the configured
                 default TTL will be used
        """
        prefixed_key = self._prefixed_key(key)
        ttl_to_use = ttl if ttl is not None else self._default_ttl

        # Define the operation to execute
        async def set_operation(client, k, v, ttl):
            await client.set(k, v, ex=ttl)
            return True

        # Execute the operation with automatic retry
        result = await self._execute_with_retry(
            "SET", set_operation, prefixed_key, value, ttl_to_use
        )

        if result is None:
            logger.warning(f"Failed to cache item with key: {key}")

    async def delete(self, key: str) -> None:
        """Delete an item from the Redis cache by its key.

        This method connects to Redis if necessary, applies the key prefix,
        and deletes the key. Redis errors are caught and logged. Automatic
        reconnection is attempted based on the configured retry policy.

        Args:
            key: The unique identifier for the cached item to delete
        """
        prefixed_key = self._prefixed_key(key)

        # Define the operation to execute
        async def delete_operation(client, k):
            await client.delete(k)
            return True

        # Execute the operation with automatic retry
        result = await self._execute_with_retry(
            "DELETE", delete_operation, prefixed_key
        )

        if result is None:
            logger.warning(f"Failed to delete item with key: {key}")

    async def clear(self) -> None:
        """Clear all items with our prefix from Redis cache.

        This method connects to Redis if necessary and uses the SCAN command
        to find and delete all keys with our prefix. This is safer than using
        KEYS in production environments. Redis errors are caught and logged.
        Automatic reconnection is attempted based on the configured retry policy.

        Note: This operation only clears keys with the configured prefix, not
        the entire Redis database, to avoid affecting other applications.
        """
        pattern = f"{self._key_prefix}*"

        # Define the clear operation function
        async def clear_operation(client, pattern):
            cursor = b"0"
            count = 0
            batch_size = 100  # Number of keys to scan at once

            # Use the SCAN command to iterate through keys matching our pattern
            while True:
                # Handle the cursor conversion properly
                cursor_int = (
                    int(cursor.decode("utf-8"))
                    if isinstance(cursor, bytes)
                    else int(cursor)
                )

                # Scan for matching keys
                cursor, keys = await client.scan(
                    cursor=cursor_int, match=pattern, count=batch_size
                )

                # Delete any found keys
                if keys:
                    await client.delete(*keys)
                    count += len(keys)

                # Check if we've completed the scan
                if cursor == b"0" or cursor == "0" or cursor == 0:
                    break

            return count

        # Execute the operation with automatic retry
        result = await self._execute_with_retry("CLEAR", clear_operation, pattern)

        if result is None:
            logger.warning("Failed to clear cache")

    async def close(self) -> None:
        """Close the Redis connection and release all resources.

        This method properly closes the Redis connection and connection pool,
        releasing network resources. It is safe to call multiple times and handles
        exceptions gracefully.
        """
        if self._redis:
            try:
                logger.debug("Closing Redis connection...")
                await self._redis.aclose()
                logger.debug("Redis connection closed successfully")
            except redis.RedisError as e:
                logger.error(f"Error closing Redis connection: {e}")
            except Exception as e:
                logger.error(f"Unexpected error closing Redis connection: {e}")
            finally:
                self._redis = None

        # Reset connection state
        self._reconnect_attempts = 0
        self._last_connect_error = None

        # Connection pool cleanup happens through Redis client's aclose()
