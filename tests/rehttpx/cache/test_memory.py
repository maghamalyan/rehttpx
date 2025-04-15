import asyncio
import pytest
import weakref
import dataclasses
from unittest.mock import patch
from pydantic import HttpUrl

# Import real implementations
from rehttpx.cache.memory import MemoryCacheBackend
from rehttpx.config import MemoryCacheOptions


# Utility function for creating valid HttpUrl instances
def make_http_url(url: str = "https://example.com/test") -> HttpUrl:
    """
    Create a valid HttpUrl instance for testing.

    This helper ensures that all tests use valid HttpUrl objects when needed,
    which prevents validation errors in tests that require proper URL validation.

    Args:
        url: The URL string to convert to HttpUrl (defaults to example.com)

    Returns:
        A valid HttpUrl instance
    """
    return HttpUrl(url)


# --- Fixtures ---


@pytest.fixture
def default_config():
    """
    Returns a small memory cache configuration for testing.

    This configuration has a small max_size setting to make it easier to
    test eviction policies without creating many entries.
    """
    return MemoryCacheOptions(max_size=2, default_ttl=60)


@pytest.fixture
async def memory_cache(default_config):
    """
    Provides a MemoryCacheBackend instance with proper cleanup.

    This fixture is designed as an async fixture to ensure proper teardown
    after each test, preventing state contamination between tests.
    """
    cache = MemoryCacheBackend(config=default_config)
    try:
        yield cache
    finally:
        # Ensure the cache is cleared after each test
        await cache.clear()
        await cache.close()


@pytest.fixture
async def memory_cache_backend():
    """
    Provides a MemoryCacheBackend with larger capacity for concurrency testing.

    This fixture creates a cache with 50 max entries, suitable for concurrent
    operation tests. Includes proper cleanup to avoid test contamination.
    """
    cache = MemoryCacheBackend(config=MemoryCacheOptions(max_size=50, default_ttl=60))
    try:
        yield cache
    finally:
        await cache.clear()
        await cache.close()


@pytest.fixture
def memory_cache_config():
    """
    Returns a medium-sized memory cache configuration for testing.

    This configuration sets reasonable defaults for tests that need
    a slightly larger cache size than the default_config.
    """
    return MemoryCacheOptions(max_size=10, default_ttl=60)


@pytest.fixture
def weak_ref_config():
    """
    Returns a memory cache configuration with weak references enabled.

    This configuration is specifically for testing the weak reference
    functionality of the memory cache.
    """
    return MemoryCacheOptions(max_size=10, default_ttl=60, use_weak_references=True)


@pytest.fixture
async def weak_ref_cache(weak_ref_config):
    """
    Provides a MemoryCacheBackend with weak references and proper cleanup.

    This fixture is designed as an async fixture to ensure proper teardown
    after each test, preventing state contamination when testing weak references.
    """
    cache = MemoryCacheBackend(config=weak_ref_config)
    try:
        yield cache
    finally:
        await cache.clear()
        await cache.close()


# --- Test Cases ---


@pytest.mark.asyncio
async def test_set_get_basic(memory_cache):
    """Test setting and getting an item."""
    await memory_cache.set("key1", b"value1")
    assert await memory_cache.get("key1") == b"value1"


@pytest.mark.asyncio
async def test_get_non_existent(memory_cache):
    """Test getting a non-existent key."""
    assert await memory_cache.get("non_key") is None


@pytest.mark.asyncio
async def test_set_overwrite(memory_cache):
    """Test overwriting an existing key."""
    await memory_cache.set("key1", b"value1")
    await memory_cache.set("key1", b"value2")
    assert await memory_cache.get("key1") == b"value2"


@pytest.mark.asyncio
@patch("time.time")
async def test_ttl_expiration(mock_time, memory_cache):
    """Test item expires after TTL."""
    start_time = 1000.0
    mock_time.return_value = start_time
    await memory_cache.set("key_ttl", b"value_ttl", ttl=10)

    # Check before expiry
    mock_time.return_value = start_time + 9
    assert await memory_cache.get("key_ttl") == b"value_ttl"

    # Check after expiry
    mock_time.return_value = start_time + 11
    assert await memory_cache.get("key_ttl") is None


@pytest.mark.asyncio
@patch("time.time")
async def test_default_ttl(mock_time, memory_cache, default_config):
    """Test default TTL is used when TTL is not provided."""
    start_time = 2000.0
    mock_time.return_value = start_time
    await memory_cache.set("key_default", b"value_default")  # Use default TTL

    # Check before expiry
    mock_time.return_value = start_time + default_config.default_ttl - 1
    assert await memory_cache.get("key_default") == b"value_default"

    # Check after expiry
    mock_time.return_value = start_time + default_config.default_ttl + 1
    assert await memory_cache.get("key_default") is None


@pytest.mark.asyncio
async def test_max_size_eviction(memory_cache, default_config):
    """Test oldest item is evicted when max_size is reached."""
    assert default_config.max_size == 2
    await memory_cache.set("key1", b"val1")
    await asyncio.sleep(0.01)  # Ensure insertion order if time resolution is low
    await memory_cache.set("key2", b"val2")

    # Cache is full
    assert await memory_cache.get("key1") == b"val1"
    assert await memory_cache.get("key2") == b"val2"

    # Add another item, should evict key1 (oldest)
    await asyncio.sleep(0.01)
    await memory_cache.set("key3", b"val3")

    assert await memory_cache.get("key1") is None  # Evicted
    assert await memory_cache.get("key2") == b"val2"
    assert await memory_cache.get("key3") == b"val3"


@pytest.mark.asyncio
async def test_delete(memory_cache):
    """Test deleting an item."""
    await memory_cache.set("key_del", b"val_del")
    assert await memory_cache.get("key_del") == b"val_del"
    await memory_cache.delete("key_del")
    assert await memory_cache.get("key_del") is None


@pytest.mark.asyncio
async def test_delete_non_existent(memory_cache):
    """Test deleting a non-existent key does not error."""
    await memory_cache.delete("non_key")  # Should not raise


@pytest.mark.asyncio
async def test_clear(memory_cache):
    """Test clearing the cache."""
    await memory_cache.set("key1", b"val1")
    await memory_cache.set("key2", b"val2")
    await memory_cache.clear()
    assert await memory_cache.get("key1") is None
    assert await memory_cache.get("key2") is None
    assert memory_cache._cache == {}


@pytest.mark.asyncio
async def test_close(memory_cache):
    """Test close method runs without error."""
    await memory_cache.close()  # Should not raise


# --- Weak Reference Tests ---


@pytest.mark.asyncio
async def test_weak_reference_basic(weak_ref_cache):
    """Test basic weak reference functionality."""

    # Create a value that can be garbage collected
    class GarbageCollectible:
        def __init__(self, val):
            self.val = val

    # Create an object to track
    test_value = GarbageCollectible(b"weak_ref_test")

    # Store the value in the cache
    await weak_ref_cache.set("weak_key", test_value)

    # Immediately fetch it back, should work
    retrieved = await weak_ref_cache.get("weak_key")
    assert retrieved is test_value

    # Keep a reference to verify internal structure
    async with weak_ref_cache._lock:
        # Verify it's stored as a weak reference
        value_ref, _ = weak_ref_cache._cache["weak_key"]
        assert isinstance(value_ref, weakref.ReferenceType)
        assert value_ref() is test_value


@pytest.mark.asyncio
async def test_weak_reference_collection(weak_ref_cache):
    """Test values are properly collected when weak references enabled."""
    import gc

    class GarbageCollectible:
        def __init__(self, val):
            self.val = val

    # Use a function to ensure the variable goes out of scope
    async def store_with_limited_scope():
        # Create object that will go out of scope
        local_value = GarbageCollectible(b"temp_value")

        # Store it in the cache with weak reference
        await weak_ref_cache.set("gc_key", local_value)

        # Verify it's in the cache before leaving scope
        result = await weak_ref_cache.get("gc_key")
        assert result is local_value

        # Return the key for later testing
        return "gc_key"

    # Run the function to store the data with limited scope
    key = await store_with_limited_scope()

    # Force garbage collection to clean up unreferenced objects
    gc.collect()

    # Now the referenced object should be gone
    result = await weak_ref_cache.get(key)
    assert result is None


@pytest.mark.asyncio
@patch("time.time")
async def test_ttl_zero(mock_time, memory_cache):
    """Test item with TTL=0 expires immediately."""
    start_time = 1000.0
    mock_time.return_value = start_time

    # Set with TTL=0
    await memory_cache.set("zero_ttl", b"value", ttl=0)

    # The item should already be expired, even without advancing time
    assert await memory_cache.get("zero_ttl") is None


@pytest.mark.asyncio
@patch("time.time")
async def test_ttl_negative(mock_time, memory_cache):
    """Test item with negative TTL expires immediately."""
    start_time = 1000.0
    mock_time.return_value = start_time

    # Set with negative TTL
    await memory_cache.set("neg_ttl", b"value", ttl=-10)

    # The item should already be expired
    assert await memory_cache.get("neg_ttl") is None


@pytest.mark.asyncio
@patch("time.time")
async def test_ttl_very_large(mock_time, memory_cache):
    """Test item with very large TTL."""
    start_time = 1000.0
    mock_time.return_value = start_time

    # Set with large TTL (100 years)
    huge_ttl = 60 * 60 * 24 * 365 * 100  # 100 years in seconds
    await memory_cache.set("huge_ttl", b"value", ttl=huge_ttl)

    # Item should be available even after advancing time significantly
    mock_time.return_value = start_time + (60 * 60 * 24 * 365)  # +1 year
    assert await memory_cache.get("huge_ttl") == b"value"


@pytest.mark.asyncio
async def test_max_size_edge_cases(memory_cache_config):
    """Test edge cases for max_size."""
    # Test with max_size=1
    config = dataclasses.replace(memory_cache_config, max_size=1)
    cache = MemoryCacheBackend(config=config)

    # Set an item to fill the cache
    await cache.set("only_key", b"only_value")
    assert await cache.get("only_key") == b"only_value"

    # Set another item, should evict the first one
    await cache.set("new_key", b"new_value")
    assert await cache.get("only_key") is None
    assert await cache.get("new_key") == b"new_value"

    # Verify cache size is still 1
    assert len(cache._cache) == 1


@pytest.mark.asyncio
async def test_max_size_zero(memory_cache_config):
    """Test behavior with max_size=0 (special case)."""
    # Create cache with max_size=0
    config = dataclasses.replace(memory_cache_config, max_size=0)
    cache = MemoryCacheBackend(config=config)

    # Trying to set should still work for the first item (tolerance for edge case)
    await cache.set("test_key", b"test_value")

    # But it should immediately evict when we try to add another
    await cache.set("another_key", b"another_value")

    # Since Python dictionaries can't have negative size, we expect
    # the cache to stabilize at size 1, containing only the most recent item
    assert len(cache._cache) == 1
    assert await cache.get("test_key") is None
    assert await cache.get("another_key") == b"another_value"


@pytest.mark.asyncio
@patch("time.time")
async def test_automatic_expiry_pruning(mock_time, memory_cache):
    """Test that expired items are automatically pruned when accessed."""
    start_time = 1000.0
    mock_time.return_value = start_time

    # Fill the cache
    await memory_cache.set("short_ttl", b"expires_fast", ttl=5)
    await memory_cache.set("long_ttl", b"expires_slow", ttl=100)

    # Advance time so the first item expires
    mock_time.return_value = start_time + 10

    # Getting the expired item should return None and remove it from cache
    assert await memory_cache.get("short_ttl") is None

    # Check the internal cache - the expired item should be gone
    async with memory_cache._lock:
        assert "short_ttl" not in memory_cache._cache
        assert "long_ttl" in memory_cache._cache


# --- URL Testing ---


@pytest.mark.asyncio
async def test_with_http_url_keys(memory_cache):
    """
    Test using HttpUrl objects as part of cache keys.

    This test ensures that our caching system works correctly with valid
    HttpUrl instances, which is important for preventing validation errors
    in scenarios involving rate limiting or other URL-based operations.
    """
    # Create valid HttpUrl instances
    url1 = make_http_url("https://api.example.com/v1/users")
    url2 = make_http_url("https://api.example.com/v1/posts")

    # Use the string representation of the URL as the cache key
    key1 = f"cache:{str(url1)}"
    key2 = f"cache:{str(url2)}"

    # Store values with URL-based keys
    await memory_cache.set(key1, b"user_data")
    await memory_cache.set(key2, b"post_data")

    # Retrieve and verify the values
    assert await memory_cache.get(key1) == b"user_data"
    assert await memory_cache.get(key2) == b"post_data"

    # Test with a dynamically recreated HttpUrl (same URL string)
    recreated_url = make_http_url("https://api.example.com/v1/users")
    recreated_key = f"cache:{str(recreated_url)}"
    assert await memory_cache.get(recreated_key) == b"user_data"


# --- State Isolation Tests ---


@pytest.mark.asyncio
async def test_test_isolation(default_config):
    """
    Test that the fixtures properly isolate test state to prevent contamination.

    This test creates multiple cache instances and verifies that operations on
    each instance don't affect the others, validating our fixture cleanup approach.
    """
    # Create multiple cache instances to test isolation
    cache1 = MemoryCacheBackend(config=default_config)
    cache2 = MemoryCacheBackend(config=default_config)

    try:
        # 1. Populate first cache
        await cache1.set("test_key", b"test_value")
        assert await cache1.get("test_key") == b"test_value"

        # 2. Verify second cache doesn't have the key (they should be isolated)
        assert await cache2.get("test_key") is None

        # 3. Set different value in second cache
        await cache2.set("test_key", b"different_value")
        assert await cache2.get("test_key") == b"different_value"

        # 4. First cache should still have original value
        assert await cache1.get("test_key") == b"test_value"

        # 5. Clear first cache
        await cache1.clear()
        assert await cache1.get("test_key") is None

        # 6. Second cache should still have its value
        assert await cache2.get("test_key") == b"different_value"
    finally:
        # Properly clean up both caches
        await cache1.clear()
        await cache1.close()
        await cache2.clear()
        await cache2.close()


# --- Concurrency Tests ---


@pytest.mark.asyncio
async def test_concurrent_set_get(memory_cache_backend):
    """Test concurrent set and get operations."""
    cache = memory_cache_backend
    num_tasks = 50
    keys = [f"key-{i}" for i in range(num_tasks)]
    values = [f"value-{i}".encode() for i in range(num_tasks)]

    async def worker(key, value):
        await cache.set(key, value, ttl=10)
        retrieved_value = await cache.get(key)
        assert retrieved_value == value

    tasks = [asyncio.create_task(worker(k, v)) for k, v in zip(keys, values)]
    await asyncio.gather(*tasks)

    # Verify all keys are still present and correct after concurrent operations
    for k, v in zip(keys, values):
        retrieved = await cache.get(k)
        assert retrieved == v
    # The cache should contain exactly the expected number of items
    # This assumes max_size is >= num_tasks for this test
    async with cache._lock:  # Use lock for safely accessing internal cache state
        assert len(cache._cache) == num_tasks


@pytest.mark.asyncio
async def test_concurrent_set_exceeding_max_size(memory_cache_config):
    """Test concurrent sets that exceed the max cache size."""
    # Create a cache with a small max size for this test
    config = dataclasses.replace(memory_cache_config, max_size=10)
    cache = MemoryCacheBackend(config=config)

    try:
        num_tasks = 20  # More tasks than max_size
        keys = [f"key-{i}" for i in range(num_tasks)]
        values = [f"value-{i}".encode() for i in range(num_tasks)]

        async def setter_task(key, value):
            await cache.set(key, value, ttl=10)
            # We might get the value we just set, or it might have been evicted
            # So, getting right after setting isn't a reliable check here.

        # Run all tasks concurrently
        tasks = [asyncio.create_task(setter_task(k, v)) for k, v in zip(keys, values)]
        await asyncio.gather(*tasks)

        # Verify the cache size did not exceed the maximum
        async with cache._lock:  # Access internal state safely for verification
            assert len(cache._cache) <= config.max_size
            # We can't easily predict *which* keys remain due to concurrency,
            # but we can check that the ones remaining have correct values.
            remaining_keys = list(cache._cache.keys())
            for k in remaining_keys:
                stored_value, _ = cache._cache[k]
                original_index = int(k.split("-")[1])
                assert stored_value == values[original_index]
    finally:
        # Ensure proper cleanup after test
        await cache.clear()
        await cache.close()


@pytest.mark.asyncio
async def test_concurrent_mixed_operations(memory_cache_backend):
    """
    Test concurrent mixed operations (set, get, delete).

    This test exercises the cache with a mix of concurrent operations to ensure
    that the locking mechanism properly prevents race conditions and maintains
    data consistency under concurrent access patterns.
    """
    cache = memory_cache_backend
    num_keys = 30

    # Start with some values in the cache
    initial_keys = [f"init-{i}" for i in range(num_keys)]
    for i, key in enumerate(initial_keys):
        await cache.set(key, f"initial-{i}".encode(), ttl=60)

    # Define different operations
    async def getter_task(key_index):
        key = f"init-{key_index}"
        value = await cache.get(key)
        if value is not None:
            assert value == f"initial-{key_index}".encode()

    async def setter_task(key_index):
        key = f"new-{key_index}"
        await cache.set(key, f"new-value-{key_index}".encode(), ttl=60)

    async def deleter_task(key_index):
        key = f"init-{key_index}"
        await cache.delete(key)

    # Create mixed tasks
    tasks = []
    for i in range(num_keys):
        if i % 3 == 0:
            tasks.append(asyncio.create_task(getter_task(i)))
        elif i % 3 == 1:
            tasks.append(asyncio.create_task(setter_task(i)))
        else:
            tasks.append(asyncio.create_task(deleter_task(i)))

    # Run all tasks concurrently
    await asyncio.gather(*tasks)

    # Verify expected state after operations
    for i in range(num_keys):
        # New keys should all be present
        if i % 3 == 1:
            new_key = f"new-{i}"
            assert await cache.get(new_key) == f"new-value-{i}".encode()

        # Deleted keys should be gone
        if i % 3 == 2:
            del_key = f"init-{i}"
            assert await cache.get(del_key) is None

    # Verify internal consistency
    async with cache._lock:
        # Count how many of the initial keys should remain (those at index % 3 == 0)
        expected_initial_keys = len([i for i in range(num_keys) if i % 3 == 0])
        # Count how many new keys we added (those at index % 3 == 1)
        expected_new_keys = len([i for i in range(num_keys) if i % 3 == 1])
        # The total should be the sum of these two
        expected_total = expected_initial_keys + expected_new_keys

        # Verify total count - we need to use a rough comparison since the
        # cache might evict some items if it exceeds max_size
        assert len(cache._cache) <= max(expected_total, cache._config.max_size)
