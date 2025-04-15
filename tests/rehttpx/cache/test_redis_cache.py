import pytest
import redis.asyncio as redis
from unittest.mock import patch, AsyncMock, MagicMock, call
import asyncio

from rehttpx.cache.backend.redis import RedisCacheBackend
from rehttpx.cache import RedisCacheBackendConfig


# --- Fixtures ---


@pytest.fixture
def redis_config():
    """Provides a standard RedisCacheOptions configuration for tests."""
    return RedisCacheBackendConfig(
        key_prefix="test:",
        default_ttl=60,
        min_connections=1,
        max_connections=5,
        reconnect_attempts=1,
        reconnect_delay=0.01,  # Fast reconnect for tests
    )


@pytest.fixture
async def mock_redis_instance():
    """
    Provides a mock redis.Redis instance with async methods.

    This fixture is designed as an async fixture to ensure proper teardown
    of any async resources and to match the usage pattern of real Redis connections.
    """
    mock = AsyncMock(spec=redis.Redis)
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
async def redis_cache(redis_config, mock_redis_instance):
    """
    Provides a RedisCacheBackend instance with a mocked Redis client.

    The fixture handles setup of the cache with a mocked Redis instance and
    ensures proper cleanup after each test by calling close().
    """
    # Patch redis.Redis class to return our mock instance upon call
    with patch(
        "redis.asyncio.Redis", return_value=mock_redis_instance
    ) as mock_redis_class:
        cache = RedisCacheBackend(config=redis_config)

        # Store mocks for assertions
        cache._mock_redis_class = mock_redis_class
        cache._mock_redis_instance = mock_redis_instance

        try:
            yield cache
        finally:
            # Always ensure the cache is closed after the test
            await cache.close()


# --- Test Cases ---


# 1. Initialization & Connection
@pytest.mark.asyncio
async def test_init_does_not_connect(redis_config):
    """Test __init__ does not create a Redis connection."""
    with patch("redis.asyncio.Redis") as mock_redis_class:
        cache = RedisCacheBackend(config=redis_config)
        assert cache._redis is None  # Check internal state
        mock_redis_class.assert_not_called()  # Ensure Redis() wasn't called
        await cache.close()  # Cleanup


@pytest.mark.asyncio
async def test_first_operation_connects(redis_cache):
    """Test first operation triggers connection and ping."""
    # redis_cache fixture already patches Redis class
    mock_redis_class = redis_cache._mock_redis_class
    mock_redis_instance = redis_cache._mock_redis_instance

    # Assert not connected initially (internal state)
    assert redis_cache._redis is None

    # Perform a GET operation
    await redis_cache.get("some_key")

    # Assert connection was attempted and ping was called
    mock_redis_class.assert_called_once()  # Check Redis(...) was called
    mock_redis_instance.ping.assert_awaited_once()  # Check connection verified
    assert redis_cache._redis is mock_redis_instance  # Check instance assignment


@pytest.mark.asyncio
async def test_connection_failure():
    """Test connection failure during _ensure_connected."""
    # Create a proper config object instead of using the fixture
    config = RedisCacheBackendConfig(
        key_prefix="test:",
        default_ttl=60,
        min_connections=0,  # Explicitly set this to avoid MagicMock issues
        reconnect_attempts=1,  # Limit reconnection attempts for faster test
    )

    # Setup the mock Redis factory to raise an error
    with patch(
        "redis.asyncio.Redis", side_effect=redis.ConnectionError("Failed to connect")
    ):
        # Also patch sleep to avoid actual waiting
        with patch("asyncio.sleep", return_value=None):
            cache = RedisCacheBackend(config=config)

            try:
                # Try an operation that requires connection
                result = await cache.get("some_key")
                # Operation should fail gracefully
                assert result is None
                # Connection should not be established
                assert cache._redis is None
            finally:
                # Always clean up
                await cache.close()


# 2. Basic Operations
@pytest.mark.asyncio
async def test_get_hit(redis_cache):
    """Test cache hit."""
    key, value = "hit_key", b"hit_value"
    redis_cache._mock_redis_instance.get.return_value = value

    result = await redis_cache.get(key)

    assert result == value
    redis_cache._mock_redis_instance.get.assert_awaited_with("test:hit_key")


@pytest.mark.asyncio
async def test_get_miss(redis_cache):
    """Test cache miss."""
    key = "miss_key"
    redis_cache._mock_redis_instance.get.return_value = None

    result = await redis_cache.get(key)

    assert result is None
    redis_cache._mock_redis_instance.get.assert_awaited_with("test:miss_key")


@pytest.mark.asyncio
async def test_set_explicit_ttl(redis_cache, redis_config):
    """Test set with explicit TTL."""
    await redis_cache.set("key_ttl", b"value_ttl", ttl=120)

    redis_cache._mock_redis_instance.set.assert_awaited_with(
        "test:key_ttl", b"value_ttl", ex=120
    )


@pytest.mark.asyncio
async def test_set_default_ttl(redis_cache, redis_config):
    """Test set uses default TTL when not provided."""
    await redis_cache.set("key_default", b"value_default")

    redis_cache._mock_redis_instance.set.assert_awaited_with(
        "test:key_default", b"value_default", ex=redis_config.default_ttl
    )


@pytest.mark.asyncio
async def test_delete(redis_cache):
    """Test delete operation."""
    await redis_cache.delete("key_to_del")

    redis_cache._mock_redis_instance.delete.assert_awaited_with("test:key_to_del")


# 3. Clear Operation
@pytest.mark.asyncio
async def test_clear_no_keys(redis_cache):
    """Test clear when no keys match the prefix."""
    redis_cache._mock_redis_instance.scan.return_value = (
        b"0",
        [],
    )  # Simulate no keys found

    await redis_cache.clear()

    redis_cache._mock_redis_instance.scan.assert_awaited_with(
        cursor=0, match="test:*", count=100
    )
    redis_cache._mock_redis_instance.delete.assert_not_awaited()


@pytest.mark.asyncio
async def test_clear_with_keys(redis_cache):
    """Test clear deletes keys found by scan."""
    keys_to_delete = [b"test:key1", b"test:key2"]
    redis_cache._mock_redis_instance.scan.return_value = (b"0", keys_to_delete)

    await redis_cache.clear()

    redis_cache._mock_redis_instance.scan.assert_awaited_with(
        cursor=0, match="test:*", count=100
    )
    redis_cache._mock_redis_instance.delete.assert_awaited_with(*keys_to_delete)


@pytest.mark.asyncio
async def test_clear_with_pagination(redis_cache):
    """Test clear handles scan pagination."""
    keys1 = [b"test:batch1_a", b"test:batch1_b"]
    keys2 = [b"test:batch2_a"]
    redis_cache._mock_redis_instance.scan.side_effect = [
        (b"5", keys1),  # First call returns cursor 5 and keys1
        (b"0", keys2),  # Second call returns cursor 0 and keys2
    ]

    await redis_cache.clear()

    assert redis_cache._mock_redis_instance.scan.await_count == 2
    redis_cache._mock_redis_instance.scan.assert_has_awaits(
        [
            call(cursor=0, match="test:*", count=100),
            call(cursor=5, match="test:*", count=100),
        ]
    )
    assert redis_cache._mock_redis_instance.delete.await_count == 2
    redis_cache._mock_redis_instance.delete.assert_has_awaits(
        [call(*keys1), call(*keys2)]
    )


# 4. Error Handling
@pytest.mark.asyncio
async def test_get_redis_error(redis_cache, caplog):
    """Test graceful handling of RedisError during get."""
    redis_cache._mock_redis_instance.get.side_effect = redis.RedisError("GET failed")

    result = await redis_cache.get("mykey")

    assert result is None
    assert "Redis error during GET: GET failed" in caplog.text


# 5. Close Operation
@pytest.mark.asyncio
async def test_close(redis_cache):
    """Test close calls redis client close."""
    # Trigger connection first
    await redis_cache.get("dummy")
    assert redis_cache._redis is not None

    # Now close
    await redis_cache.close()

    redis_cache._mock_redis_instance.aclose.assert_awaited_once()  # Check aclose


@pytest.mark.asyncio
async def test_close_not_connected(redis_cache):
    """Test close does nothing if not connected."""
    # Ensure not connected (no operations performed yet)
    assert redis_cache._redis is None

    # Close without triggering connection
    await redis_cache.close()

    redis_cache._mock_redis_instance.aclose.assert_not_awaited()


@pytest.mark.asyncio
async def test_close_redis_error(redis_cache, caplog):
    """Test graceful handling of RedisError during close."""
    # Trigger connection
    await redis_cache.get("dummy")
    assert redis_cache._redis is not None

    # Setup error on close
    redis_cache._mock_redis_instance.aclose.side_effect = redis.RedisError(
        "Close failed"
    )

    # Close
    await redis_cache.close()  # Should not raise

    assert "Error closing Redis connection: Close failed" in caplog.text
    assert redis_cache._redis is None  # Should still be reset


# 6. Connection Pooling
@pytest.mark.asyncio
async def test_connection_pool_config():
    """Test that connection pool is properly configured."""
    # Create a Redis cache with pool configuration
    config = RedisCacheBackendConfig(use_connection_pool=True, max_connections=15)

    # This is a modified patch that targets the specific function and module
    # where ConnectionPool is actually imported and used
    with patch("rehttpx.cache.backend.redis.ConnectionPool") as mock_pool_class:
        # Configure mock
        mock_pool = MagicMock()
        mock_pool_class.return_value = mock_pool

        # Also patch Redis to prevent actual connection attempts
        with patch("rehttpx.cache.backend.redis.redis.Redis") as mock_redis_class:
            mock_redis = MagicMock()
            mock_redis.ping = AsyncMock(return_value=True)
            mock_redis.get = AsyncMock(return_value=b"test")
            mock_redis_class.return_value = mock_redis

            # Create cache instance
            cache = RedisCacheBackend(config=config)

            try:
                # Make a request to initialize connection
                await cache.get("test_key")

                # Verify pool was created
                assert mock_pool_class.called, "ConnectionPool was not created"

                # Verify Redis was created with the pool
                assert mock_redis_class.called, "Redis client was not created"

                # Success if we get here with no errors
                assert cache is not None
            finally:
                # Clean up
                await cache.close()


# 7. Reconnection Tests
@pytest.mark.asyncio
async def test_reconnection_after_error():
    """Test reconnection after a connection error."""
    # Create a config with reconnection enabled
    config = RedisCacheBackendConfig(
        reconnect_attempts=2,
        reconnect_delay=0.01,  # Fast for testing
    )

    # First create a Redis client that fails on ping
    mock_redis1 = AsyncMock()
    mock_redis1.ping.side_effect = redis.ConnectionError("Connection lost")

    # Then create one that succeeds
    mock_redis2 = AsyncMock()
    mock_redis2.ping.return_value = True
    mock_redis2.get.return_value = b"test_value"

    # Set up the mock to return different instances on successive calls
    with patch(
        "rehttpx.cache.backend.redis.redis.Redis",
        side_effect=[mock_redis1, mock_redis2],
    ):
        # Also patch sleep to avoid actual waiting
        with patch("asyncio.sleep", return_value=None):
            # Create the cache
            cache = RedisCacheBackend(config=config)

            try:
                # First call - should fail and reconnect
                result = await cache.get("test_key")

                # Verify we got the right result after reconnection
                assert result == b"test_value", (
                    "Should have reconnected and received the value"
                )
            finally:
                # Clean up
                await cache.close()


@pytest.mark.asyncio
async def test_operation_retry(redis_config):
    """Test that operations are retried using a simulated Redis connection error pattern."""
    # Create a fresh mock Redis client where get() fails once then succeeds
    redis_client = AsyncMock()
    redis_client.ping.return_value = True

    # Set up different behaviors for each call to get()
    get_responses = [redis.ConnectionError("Connection error during GET"), b"success"]
    redis_client.get = AsyncMock(side_effect=get_responses)

    # Patch the Redis class to return our controlled client
    with patch("redis.asyncio.Redis", return_value=redis_client):
        # Also patch sleep to avoid actual waiting
        with patch("asyncio.sleep", return_value=None):
            # Create cache with the fixture config
            cache = RedisCacheBackend(config=redis_config)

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
async def test_concurrent_set_get(redis_config, mock_redis_instance):
    """Test concurrent set and get operations against Redis."""
    # Modify the mock to simulate actual storage
    mock_redis_instance.simulate_storage()

    # Patch Redis to return our enhanced mock with storage simulation
    with patch("redis.asyncio.Redis", return_value=mock_redis_instance):
        # Create a new cache instance
        cache = RedisCacheBackend(config=redis_config)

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
async def test_full_cache_lifecycle(redis_config):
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

    # Patch Redis class to return our enhanced mock
    with patch("redis.asyncio.Redis", return_value=mock_redis):
        # Create the cache
        cache = RedisCacheBackend(config=redis_config)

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
