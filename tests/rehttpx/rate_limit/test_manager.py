import asyncio
import pytest
import time
from unittest.mock import patch

from rehttpx.rate_limit.manager import GlobalRateLimitManager
from rehttpx.rate_limit.bucket import TokenBucket


@pytest.fixture
async def manager():
    # Clear the singleton instance before each test
    GlobalRateLimitManager._instance = None
    return GlobalRateLimitManager()


@pytest.mark.asyncio
async def test_manager_singleton(manager):
    """Test that the manager is a singleton."""
    # Create a second instance that should be the same
    manager2 = GlobalRateLimitManager()
    assert manager is manager2


@pytest.mark.asyncio
async def test_get_client_bucket(manager):
    """Test getting a client bucket."""
    # Get a bucket for client1
    bucket1 = await manager.get_client_bucket("client1", 10.0, 10)

    # Should be a TokenBucket instance
    assert isinstance(bucket1, TokenBucket)
    assert bucket1.rate == 10.0
    assert bucket1.max_tokens == 10

    # Getting the same bucket again should return the same instance
    bucket2 = await manager.get_client_bucket("client1", 10.0, 10)
    assert bucket1 is bucket2

    # Getting a bucket for a different client should return a different instance
    bucket3 = await manager.get_client_bucket("client2", 10.0, 10)
    assert bucket1 is not bucket3


@pytest.mark.asyncio
async def test_get_host_bucket(manager):
    """Test getting a host bucket."""
    # Get a bucket for client1, host1
    bucket1 = await manager.get_host_bucket("client1", "host1", 10.0, 10)

    # Should be a TokenBucket instance
    assert isinstance(bucket1, TokenBucket)
    assert bucket1.rate == 10.0
    assert bucket1.max_tokens == 10

    # Getting the same bucket again should return the same instance
    bucket2 = await manager.get_host_bucket("client1", "host1", 10.0, 10)
    assert bucket1 is bucket2

    # Getting a bucket for a different host should return a different instance
    bucket3 = await manager.get_host_bucket("client1", "host2", 10.0, 10)
    assert bucket1 is not bucket3

    # Getting a bucket for a different client but same host should return a different instance
    bucket4 = await manager.get_host_bucket("client2", "host1", 10.0, 10)
    assert bucket1 is not bucket4


@pytest.mark.asyncio
async def test_concurrent_get_buckets(manager):
    """Test concurrent bucket access."""

    # Create multiple concurrent tasks to get client buckets
    async def get_client_bucket(client_id):
        return await manager.get_client_bucket(client_id, 10.0, 10)

    client_tasks = [
        asyncio.create_task(get_client_bucket(f"client{i}")) for i in range(5)
    ]

    client_buckets = await asyncio.gather(*client_tasks)

    # Should have 5 unique buckets
    assert len(client_buckets) == 5
    assert len(set(client_buckets)) == 5  # All unique

    # Create multiple concurrent tasks to get host buckets for the same client
    async def get_host_bucket(host):
        return await manager.get_host_bucket("client1", host, 10.0, 10)

    host_tasks = [asyncio.create_task(get_host_bucket(f"host{i}")) for i in range(5)]

    host_buckets = await asyncio.gather(*host_tasks)

    # Should have 5 unique buckets
    assert len(host_buckets) == 5
    assert len(set(host_buckets)) == 5  # All unique


@pytest.mark.asyncio
async def test_concurrent_same_bucket(manager):
    """Test concurrent access to the same bucket."""

    # Multiple tasks getting the same client bucket
    async def get_same_client_bucket():
        return await manager.get_client_bucket("shared_client", 10.0, 10)

    tasks = [asyncio.create_task(get_same_client_bucket()) for _ in range(5)]

    buckets = await asyncio.gather(*tasks)

    # All tasks should get the same bucket instance
    assert len(buckets) == 5
    assert len(set(buckets)) == 1  # Only 1 unique bucket


@pytest.mark.asyncio
async def test_set_cleanup_threshold(manager):
    """Test setting the cleanup threshold."""
    # Default should be 30 minutes (1800 seconds)
    assert manager._cleanup_threshold == 30 * 60

    # Set a new threshold
    manager.set_cleanup_threshold(60)
    assert manager._cleanup_threshold == 60

    # Negative values should raise an error
    with pytest.raises(ValueError):
        manager.set_cleanup_threshold(-10)

    with pytest.raises(ValueError):
        manager.set_cleanup_threshold(0)


@pytest.mark.asyncio
async def test_cleanup_unused_client_buckets(manager):
    """Test cleanup of unused client buckets."""
    # Get buckets for multiple clients
    await manager.get_client_bucket("active_client", 10.0, 10)
    await manager.get_client_bucket("inactive_client", 10.0, 10)

    # Mock time.monotonic() to simulate time passing for inactive client
    original_monotonic = time.monotonic
    current_time = original_monotonic()

    # Simulate access time updates - inactive client accessed 2 minutes ago,
    # active client accessed just now
    manager._client_last_accessed["inactive_client"] = current_time - 120
    manager._client_last_accessed["active_client"] = current_time

    # Clean up buckets older than 1 minute
    with patch("time.monotonic", return_value=current_time):
        removed = await manager.cleanup_unused_buckets(threshold_seconds=60)

    # Should have removed the inactive client bucket only
    assert removed == 1
    assert "active_client" in manager._client_buckets
    assert "inactive_client" not in manager._client_buckets
    assert "active_client" in manager._client_last_accessed
    assert "inactive_client" not in manager._client_last_accessed


@pytest.mark.asyncio
async def test_cleanup_unused_host_buckets(manager):
    """Test cleanup of unused host buckets."""
    # Get buckets for client with multiple hosts
    await manager.get_host_bucket("client1", "active_host", 10.0, 10)
    await manager.get_host_bucket("client1", "inactive_host", 10.0, 10)

    # Mock time.monotonic() to simulate time passing for inactive host
    original_monotonic = time.monotonic
    current_time = original_monotonic()

    # Simulate access time updates - inactive host accessed 2 minutes ago,
    # active host accessed just now
    manager._host_last_accessed["client1"]["inactive_host"] = current_time - 120
    manager._host_last_accessed["client1"]["active_host"] = current_time

    # Clean up buckets older than 1 minute
    with patch("time.monotonic", return_value=current_time):
        removed = await manager.cleanup_unused_buckets(threshold_seconds=60)

    # Should have removed the inactive host bucket only
    assert removed == 1
    assert "active_host" in manager._host_buckets["client1"]
    assert "inactive_host" not in manager._host_buckets["client1"]
    assert "active_host" in manager._host_last_accessed["client1"]
    assert "inactive_host" not in manager._host_last_accessed["client1"]


@pytest.mark.asyncio
async def test_cleanup_all_host_buckets_for_client(manager):
    """Test cleanup of all host buckets for a client."""
    # Set up a client with host buckets that will all be inactive
    await manager.get_host_bucket("inactive_client", "host1", 10.0, 10)
    await manager.get_host_bucket("inactive_client", "host2", 10.0, 10)

    # And another client that will stay active
    await manager.get_host_bucket("active_client", "host1", 10.0, 10)

    # Mock time.monotonic() to simulate time passing
    current_time = time.monotonic()

    # Simulate all host buckets for inactive_client being old
    manager._host_last_accessed["inactive_client"]["host1"] = current_time - 120
    manager._host_last_accessed["inactive_client"]["host2"] = current_time - 120
    manager._host_last_accessed["active_client"]["host1"] = current_time

    # Clean up buckets older than 1 minute
    with patch("time.monotonic", return_value=current_time):
        removed = await manager.cleanup_unused_buckets(threshold_seconds=60)

    # Should have removed both inactive host buckets
    assert removed == 2

    # The entire inactive_client dict should be removed from host_buckets
    assert "inactive_client" not in manager._host_buckets
    assert "inactive_client" not in manager._host_last_accessed

    # Active client should remain
    assert "active_client" in manager._host_buckets
    assert "host1" in manager._host_buckets["active_client"]


@pytest.mark.asyncio
async def test_concurrent_cleanup(manager):
    """Test concurrent cleanup operations."""
    # Create several clients and hosts
    for i in range(5):
        await manager.get_client_bucket(f"client{i}", 10.0, 10)
        for j in range(3):
            await manager.get_host_bucket(f"client{i}", f"host{j}", 10.0, 10)

    # Make some of them inactive (clients 0, 2 and hosts 0, 2)
    current_time = time.monotonic()
    for i in [0, 2]:
        manager._client_last_accessed[f"client{i}"] = current_time - 120
        for j in [0, 2]:
            manager._host_last_accessed[f"client{i}"][f"host{j}"] = current_time - 120

    # Run multiple cleanup tasks concurrently
    with patch("time.monotonic", return_value=current_time):
        tasks = [
            asyncio.create_task(manager.cleanup_unused_buckets(threshold_seconds=60))
            for _ in range(3)
        ]
        results = await asyncio.gather(*tasks)

    # Since we have locks, only one task should have done the cleanup
    # and returned the count of removed buckets
    assert sum(results) > 0  # At least some buckets should be removed

    # Verify the expected clients and hosts are gone
    for i in [0, 2]:
        assert f"client{i}" not in manager._client_buckets
        assert f"client{i}" not in manager._client_last_accessed
        # Either the entire client should be gone from host buckets,
        # or specific inactive hosts should be gone
        if f"client{i}" in manager._host_buckets:
            for j in [0, 2]:
                assert f"host{j}" not in manager._host_buckets[f"client{i}"]

    # Active clients and hosts should remain
    for i in [1, 3, 4]:
        assert f"client{i}" in manager._client_buckets
        for j in [1]:  # Host 1 should be active
            if f"client{i}" in manager._host_buckets:
                assert f"host{j}" in manager._host_buckets[f"client{i}"]
