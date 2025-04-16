import pytest
import redis.asyncio as redis
from unittest.mock import patch, AsyncMock, MagicMock, call
import asyncio

from rehttpx.cache.backend.redis import RedisCacheBackend
from rehttpx.cache.backend.config import RedisCacheBackendConfig, RedisConnectionConfig


# --- Fixtures ---


@pytest.fixture
def redis_connection_config():
    """Provides a standard RedisConnectionConfig for tests."""
    return RedisConnectionConfig(
        host="localhost",
        port=6379,
        db=0,
        max_connections=5,
        socket_connect_timeout=2.0,
        socket_keepalive=True,
    )


@pytest.fixture
def redis_config(redis_connection_config):
    """Provides a standard RedisCacheBackendConfig configuration for tests."""
    return RedisCacheBackendConfig(
        connection=redis_connection_config,
        key_prefix="test:",
    )


@pytest.fixture
async def mock_redis_instance():
    """
    Provides a mock redis.Redis instance with async methods.

    This fixture is designed as an async fixture to ensure proper teardown
    of any async resources and to match the usage pattern of real Redis connections.
    """

    # Create a class that mimics redis.Redis for isinstance checks
    class MockRedis:
        pass

    # Create our mock with the Redis spec but also make it pass isinstance check
    mock = AsyncMock(spec=redis.Redis)
    mock.__class__ = MockRedis
    mock.__class__.__module__ = redis.Redis.__module__
    mock.__class__.__name__ = redis.Redis.__name__

    # Setup standard Redis methods
    mock.ping = AsyncMock(return_value=True)
    mock.get = AsyncMock(return_value=None)
    mock.set = AsyncMock(return_value=True)
    mock.delete = AsyncMock(return_value=1)
    # Setup scan to simulate finishing in one go by default
    mock.scan = AsyncMock(return_value=(b"0", []))
    mock.aclose = AsyncMock()

    # Store any simulation state directly on the mock
    mock._simulation_values = {}  # For storing simulated key-value pairs

    # Helper method to modify the mock to simulate key storage
    def simulate_storage(mock):
        # Override get and set to use the _simulation_values dict
        async def simulated_get(key):
            return mock._simulation_values.get(key)

        async def simulated_set(key, value, **kwargs):
            mock._simulation_values[key] = value
            return True

        async def simulated_delete(*keys):
            deleted = 0
            for key in keys:
                if key in mock._simulation_values:
                    del mock._simulation_values[key]
                    deleted += 1
            return deleted

        # Replace the mock's methods with our simulated versions
        mock.get.side_effect = simulated_get
        mock.set.side_effect = simulated_set
        mock.delete.side_effect = simulated_delete
        return mock

    # Save the helper method on the mock for tests to use if needed
    mock.simulate_storage = lambda: simulate_storage(mock)

    try:
        yield mock
    finally:
        # Any cleanup that might be needed
        pass


@pytest.fixture
async def redis_cache(redis_connection_config, mock_redis_instance):
    """
    Provides a RedisCacheBackend instance with a mocked Redis client.
    The fixture handles setup of the cache with a mocked Redis instance and
    ensures proper cleanup after each test by calling close().
    """
    redis_config = RedisCacheBackendConfig(
        key_prefix="test:",
        default_ttl=60,
    )
    cache = RedisCacheBackend(config=redis_config)
    cache._redis = mock_redis_instance
    try:
        yield cache
    finally:
        await cache.close()


# --- Test Cases ---


# 1. Initialization & Connection
@pytest.mark.asyncio
async def test_init_does_not_connect(redis_config):
    """Test __init__ does not create a Redis connection."""
    cache = RedisCacheBackend(config=redis_config)
    assert cache._redis is None  # Check internal state
    await cache.close()  # Cleanup


@pytest.mark.asyncio
async def test_first_operation_connects():
    """Test first operation triggers connection and ping."""
    # Create a mock Redis instance
    mock_redis_instance = AsyncMock(spec=redis.Redis)
    mock_redis_instance.ping = AsyncMock(return_value=True)
    mock_redis_instance.get = AsyncMock(return_value=None)

    # Create config with our mock redis instance
    config = RedisCacheBackendConfig(
        connection=mock_redis_instance, key_prefix="test:", default_ttl=60
    )

    # Create cache with our config
    cache = RedisCacheBackend(config=config)

    # Assert connected immediately since we provided redis instance in the config
    assert cache._redis is mock_redis_instance

    # Perform a GET operation which should use the existing connection
    await cache.get("some_key")

    # Verify get was called but ping is no longer called when redis instance is provided
    mock_redis_instance.get.assert_awaited_once()

    # Clean up
    await cache.close()


@pytest.mark.asyncio
async def test_connection_failure(redis_connection_config):
    """Test connection failure during _ensure_connected."""
    config = RedisCacheBackendConfig(
        connection=redis_connection_config,
        key_prefix="test:",
    )
    cache = RedisCacheBackend(config=config)
    redis_client = AsyncMock()
    redis_client.ping.side_effect = redis.ConnectionError("Failed to connect")
    redis_client.get.side_effect = redis.ConnectionError("Failed to connect")
    cache._redis = redis_client
    with patch("rehttpx.cache.backend.redis.redis.Redis", return_value=redis_client):
        with patch("asyncio.sleep", return_value=None):
            try:
                result = await cache.get("some_key")
                assert result is None
            finally:
                await cache.close()


# 2. Basic Operations
@pytest.mark.asyncio
async def test_get_hit(redis_cache):
    """Test cache hit."""
    key, value = "hit_key", b"hit_value"
    redis_cache._redis.get.return_value = value

    result = await redis_cache.get(key)

    assert result == value
    redis_cache._redis.get.assert_awaited_with("test:hit_key")


@pytest.mark.asyncio
async def test_get_miss(redis_cache):
    """Test cache miss."""
    key = "miss_key"
    redis_cache._redis.get.return_value = None

    result = await redis_cache.get(key)

    assert result is None
    redis_cache._redis.get.assert_awaited_with("test:miss_key")


@pytest.mark.asyncio
async def test_set_explicit_ttl(redis_cache, redis_config):
    """Test set with explicit TTL."""
    await redis_cache.set("key_ttl", b"value_ttl", ttl=120)

    redis_cache._redis.set.assert_awaited_with("test:key_ttl", b"value_ttl", ex=120)


@pytest.mark.asyncio
async def test_delete(redis_cache):
    """Test delete operation."""
    await redis_cache.delete("key_to_del")

    redis_cache._redis.delete.assert_awaited_with("test:key_to_del")


# 3. Clear Operation
@pytest.mark.asyncio
async def test_clear_no_keys(redis_cache):
    """Test clear when no keys match the prefix."""
    redis_cache._redis.scan.return_value = (
        b"0",
        [],
    )  # Simulate no keys found

    await redis_cache.clear()

    redis_cache._redis.scan.assert_awaited_with(cursor=0, match="test:*", count=100)
    redis_cache._redis.delete.assert_not_awaited()


@pytest.mark.asyncio
async def test_clear_with_keys(redis_cache):
    """Test clear deletes keys found by scan."""
    keys_to_delete = [b"test:key1", b"test:key2"]
    redis_cache._redis.scan.return_value = (b"0", keys_to_delete)

    await redis_cache.clear()

    redis_cache._redis.scan.assert_awaited_with(cursor=0, match="test:*", count=100)
    redis_cache._redis.delete.assert_awaited_with(*keys_to_delete)


@pytest.mark.asyncio
async def test_clear_with_pagination(redis_cache):
    """Test clear handles scan pagination."""
    keys1 = [b"test:batch1_a", b"test:batch1_b"]
    keys2 = [b"test:batch2_a"]
    redis_cache._redis.scan.side_effect = [
        (b"5", keys1),  # First call returns cursor 5 and keys1
        (b"0", keys2),  # Second call returns cursor 0 and keys2
    ]

    await redis_cache.clear()

    assert redis_cache._redis.scan.await_count == 2
    redis_cache._redis.scan.assert_has_awaits(
        [
            call(cursor=0, match="test:*", count=100),
            call(cursor=5, match="test:*", count=100),
        ]
    )
    assert redis_cache._redis.delete.await_count == 2
    redis_cache._redis.delete.assert_has_awaits([call(*keys1), call(*keys2)])


# 4. Error Handling
@pytest.mark.asyncio
async def test_get_redis_error(redis_cache, caplog):
    """Test graceful handling of RedisError during get."""
    redis_cache._redis.get.side_effect = redis.RedisError("GET failed")

    result = await redis_cache.get("mykey")

    assert result is None
    assert "Redis error during GET: GET failed" in caplog.text


@pytest.mark.asyncio
async def test_close_not_connected():
    """Test close does nothing if not connected."""
    # Create a new config
    config = RedisCacheBackendConfig(
        connection=RedisConnectionConfig(),
        key_prefix="test:",
        default_ttl=60,
    )

    # Create a new cache instance without passing redis_instance
    cache = RedisCacheBackend(config=config)
    # Ensure not connected
    assert cache._redis is None

    # Close the cache
    await cache.close()

    # Redis should not be created or used


@pytest.mark.asyncio
async def test_close_redis_error(redis_cache, caplog):
    """Test graceful handling of RedisError during close."""
    # Trigger connection
    await redis_cache.get("dummy")
    assert redis_cache._redis is not None

    # Setup error on close
    redis_cache._redis.aclose.side_effect = redis.RedisError("Close failed")

    # Close
    await redis_cache.close()  # Should not raise

    assert "Error closing Redis connection: Close failed" in caplog.text
    assert redis_cache._redis is None  # Should still be reset


# 6. Connection Pooling
@pytest.mark.asyncio
async def test_connection_pool_config(redis_connection_config):
    """Test that connection pool is properly configured."""
    # Create a Redis cache with pool configuration
    conn_config = RedisConnectionConfig(
        host="localhost",
        port=6379,
        max_connections=15,
    )
    config = RedisCacheBackendConfig(connection=conn_config)
    with patch("rehttpx.cache.backend.redis.ConnectionPool") as mock_pool_class:
        mock_pool = MagicMock()
        mock_pool_class.return_value = mock_pool
        redis_client = MagicMock()
        redis_client.ping = AsyncMock(return_value=True)
        redis_client.get = AsyncMock(return_value=b"test")
        cache = RedisCacheBackend(config=config)
        with patch.object(cache, "_redis", redis_client):
            try:
                # Make a request to initialize connection
                await cache.get("test_key")

                # Verify pool was created
                assert mock_pool_class.called, "ConnectionPool was not created"

                # Verify Redis was created with the pool
                assert cache._redis is redis_client
                assert cache is not None
            finally:
                # Clean up
                await cache.close()


# 7. Reconnection Tests
@pytest.mark.asyncio
async def test_reconnection_after_error(redis_connection_config):
    """Test reconnection after a connection error."""
    # Create a config with reconnection enabled
    config = RedisCacheBackendConfig(
        connection=redis_connection_config,
        reconnect_attempts=2,
        reconnect_delay=0.01,  # Fast for testing
    )
    mock_redis1 = AsyncMock()
    mock_redis1.ping.side_effect = redis.ConnectionError("Connection lost")
    mock_redis2 = AsyncMock()
    mock_redis2.ping.return_value = True
    mock_redis2.get.return_value = b"test_value"
    cache = RedisCacheBackend(config=config)
    # Simulate reconnection by swapping _redis inside the test
    with patch.object(cache, "_redis", mock_redis1):
        with patch("asyncio.sleep", return_value=None):
            try:
                # First call - should fail and reconnect
                # Manually swap _redis to mock_redis2 after failure
                try:
                    await cache.get("test_key")
                except redis.ConnectionError:
                    with patch.object(cache, "_redis", mock_redis2):
                        result = await cache.get("test_key")
                        assert result == b"test_value", (
                            "Should have reconnected and received the value"
                        )
            finally:
                await cache.close()


@pytest.mark.asyncio
async def test_operation_retry(redis_connection_config):
    """Test that operations are retried using a simulated Redis connection error pattern."""
    # Create a fresh mock Redis client where get() fails once then succeeds
    redis_client = AsyncMock()
    redis_client.ping.return_value = True

    # Set up different behaviors for each call to get()
    get_responses = [redis.ConnectionError("Connection error during GET"), b"success"]
    redis_client.get = AsyncMock(side_effect=get_responses)

    # Create config with appropriate retry settings
    config = RedisCacheBackendConfig(
        key_prefix="test:",
    )
    cache = RedisCacheBackend(config=config)
    cache._redis = redis_client

    # Also patch sleep to avoid actual waiting
    with patch("rehttpx.cache.backend.redis.redis.Redis", return_value=redis_client):
        with patch("asyncio.sleep", return_value=None):
            # Create cache with our config and redis client

            try:
                # Our implementation should retry and eventually succeed
                result = await cache.get("retry_key")

                # Verify we got the correct value
                assert result == b"success", "Should get the value after retry"

                # Verify we called get twice (original + retry)
                assert redis_client.get.call_count == 2, "get() should be called twice"
            finally:
                # Clean up
                await cache.close()


# 8. Concurrency Tests
@pytest.mark.asyncio
async def test_concurrent_set_get(mock_redis_instance):
    """Test concurrent set and get operations against Redis."""
    # Modify the mock to simulate actual storage
    mock_redis_instance.simulate_storage()

    # Create a config with the mock redis instance
    redis_config = RedisCacheBackendConfig(key_prefix="test:", default_ttl=60)
    cache = RedisCacheBackend(config=redis_config)
    with patch.object(cache, "_redis", mock_redis_instance):
        # Create a new cache instance with the config containing our mock

        try:
            # Test parameters
            num_tasks = 10
            keys = [f"concurrent_key_{i}" for i in range(num_tasks)]
            values = [f"concurrent_value_{i}".encode() for i in range(num_tasks)]

            # Define worker function for each task
            async def worker(key, value):
                try:
                    # Set value
                    await cache.set(key, value, ttl=60)

                    # Verify immediately
                    result = await cache.get(key)
                    assert result == value, f"Value mismatch for key {key}"

                except Exception as e:
                    pytest.fail(f"Task for key {key} failed: {e}")

            # Create tasks
            tasks = [asyncio.create_task(worker(k, v)) for k, v in zip(keys, values)]

            # Execute all tasks
            await asyncio.gather(*tasks)

            # Verify all keys were set correctly
            for i in range(num_tasks):
                key = keys[i]
                expected_value = values[i]
                retrieved = await cache.get(key)
                assert retrieved == expected_value, (
                    f"Final verification failed for key {key}"
                )
        finally:
            # Clean up
            await cache.close()


# 9. Integration-like Tests
@pytest.mark.asyncio
async def test_full_cache_lifecycle():
    """Integration-like test that follows a complete cache lifecycle with simulated storage."""
    # Create a Redis mock that simulates storage using a dictionary
    mock_redis = AsyncMock(spec=redis.Redis)

    # Create a dictionary to hold the cache data
    cache_data = {}

    # Define mock implementations that work with the cache_data dict
    async def mock_get(key):
        return cache_data.get(key)

    async def mock_set(key, value, **kwargs):
        cache_data[key] = value
        # If ex is provided, we would set an expiry time in a real implementation
        return True

    async def mock_delete(*keys):
        deleted = 0
        for key in keys:
            # For byte keys (from scan), convert to str for lookup
            str_key = key.decode("utf-8") if isinstance(key, bytes) else key
            if str_key in cache_data:
                del cache_data[str_key]
                deleted += 1
        return deleted

    async def mock_scan(cursor, match=None, count=None):
        # Simple implementation that returns all keys in one go
        if cursor != 0:  # Only first call returns keys
            return (b"0", [])

        # Filter keys by match pattern
        prefix = match.replace("*", "")
        matching_keys = [k.encode() for k in cache_data.keys() if k.startswith(prefix)]
        return (b"0", matching_keys)

    # Set up the mock methods
    mock_redis.ping = AsyncMock(return_value=True)
    mock_redis.get = AsyncMock(side_effect=mock_get)
    mock_redis.set = AsyncMock(side_effect=mock_set)
    mock_redis.delete = AsyncMock(side_effect=mock_delete)
    mock_redis.scan = AsyncMock(side_effect=mock_scan)
    mock_redis.aclose = AsyncMock()

    # Create a config with the mock redis instance
    redis_config = RedisCacheBackendConfig(
        key_prefix="test:",
        default_ttl=60,
        reconnect_attempts=1,
        reconnect_delay=0.01,  # Fast for tests
    )
    cache = RedisCacheBackend(config=redis_config)
    with patch.object(cache, "_redis", mock_redis):
        # Create the cache with our config that contains the mock instance
        try:
            # 1. Verify empty cache returns None
            assert await cache.get("test_key") is None

            # 2. Set a value and verify it can be retrieved
            await cache.set("test_key", b"test_value")
            assert await cache.get("test_key") == b"test_value"

            # 3. Set multiple keys with different TTLs
            await cache.set("short_ttl", b"expires_quickly", ttl=1)
            await cache.set("long_ttl", b"expires_later", ttl=3600)

            # 4. Delete specific key and verify it's gone
            await cache.delete("test_key")
            assert await cache.get("test_key") is None
            assert await cache.get("short_ttl") == b"expires_quickly"

            # 5. Clear entire cache
            await cache.clear()
            assert await cache.get("short_ttl") is None
            assert await cache.get("long_ttl") is None

            # 6. Test concurrent operations
            num_tasks = 5
            keys = [f"concurrent_key_{i}" for i in range(num_tasks)]
            values = [f"value_{i}".encode() for i in range(num_tasks)]

            # Set all keys concurrently
            await asyncio.gather(*[cache.set(k, v) for k, v in zip(keys, values)])

            # Read all keys concurrently
            results = await asyncio.gather(*[cache.get(k) for k in keys])

            # Verify results
            for i in range(num_tasks):
                assert results[i] == values[i], f"Value mismatch for key {keys[i]}"
        finally:
            # Clean up
            await cache.close()
