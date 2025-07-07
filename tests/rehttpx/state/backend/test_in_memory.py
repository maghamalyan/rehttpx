"""Comprehensive tests for InMemoryStorageBackend."""

import pytest
import asyncio
from typing import Dict, Any
from dataclasses import dataclass

from rehttpx.state.backend.in_memory import InMemoryStorageBackend
from rehttpx.state.backend.interface import StorageBackendProtocol


@dataclass
class TestState:
    """Test state object for testing."""

    name: str
    counter: int = 0
    active: bool = True


class TestInMemoryStorageBackendBasics:
    """Test basic functionality of InMemoryStorageBackend."""

    def test_backend_initialization(self):
        """Test that backend initializes properly."""
        backend = InMemoryStorageBackend()

        assert isinstance(backend.data, dict)
        assert len(backend.data) == 0
        assert isinstance(backend.lock, asyncio.Lock)

    def test_backend_implements_protocol(self):
        """Test that InMemoryStorageBackend implements StorageBackendProtocol."""
        backend = InMemoryStorageBackend()

        assert isinstance(backend, StorageBackendProtocol)

        # Should have all required methods
        required_methods = [
            "get",
            "set",
            "delete",
            "reset",
            "reset_full",
            "ensure_scope",
        ]
        for method_name in required_methods:
            assert hasattr(backend, method_name)
            assert callable(getattr(backend, method_name))

    @pytest.mark.asyncio
    async def test_backend_basic_set_and_get(self):
        """Test basic set and get operations."""
        backend = InMemoryStorageBackend()
        scope = "test_scope"
        value = {"test": "data"}

        # Set value
        await backend.set(scope, value)

        # Get value
        async with backend.get(scope) as retrieved:
            assert retrieved == value
            assert retrieved is value  # Should be the same object

    @pytest.mark.asyncio
    async def test_backend_get_nonexistent_scope(self):
        """Test getting value from non-existent scope returns None."""
        backend = InMemoryStorageBackend()

        async with backend.get("nonexistent") as value:
            assert value is None

    @pytest.mark.asyncio
    async def test_backend_delete_existing_scope(self):
        """Test deleting existing scope."""
        backend = InMemoryStorageBackend()
        scope = "delete_test"

        # Set then delete
        await backend.set(scope, {"data": "to_delete"})
        await backend.delete(scope)

        # Should be gone
        async with backend.get(scope) as value:
            assert value is None

    @pytest.mark.asyncio
    async def test_backend_delete_nonexistent_scope(self):
        """Test deleting non-existent scope doesn't raise error."""
        backend = InMemoryStorageBackend()

        # Should not raise
        await backend.delete("nonexistent")

    @pytest.mark.asyncio
    async def test_backend_reset_full(self):
        """Test reset_full clears all data."""
        backend = InMemoryStorageBackend()

        # Set multiple values
        await backend.set("scope1", {"data": 1})
        await backend.set("scope2", {"data": 2})
        await backend.set("scope3", {"data": 3})

        # Verify data exists
        assert len(backend.data) == 3

        # Reset all
        await backend.reset_full()

        # Should be empty
        assert len(backend.data) == 0

        # Verify all gone
        async with backend.get("scope1") as value:
            assert value is None
        async with backend.get("scope2") as value:
            assert value is None
        async with backend.get("scope3") as value:
            assert value is None


class TestInMemoryStorageBackendEnsureScope:
    """Test ensure_scope functionality."""

    @pytest.mark.asyncio
    async def test_ensure_scope_creates_new_state(self):
        """Test ensure_scope creates state when it doesn't exist."""
        backend = InMemoryStorageBackend()
        scope = "new_scope"

        def state_factory():
            return {"initialized": True, "counter": 0}

        # Ensure scope
        await backend.ensure_scope(scope, state_factory)

        # Should be created
        async with backend.get(scope) as value:
            assert value == {"initialized": True, "counter": 0}

    @pytest.mark.asyncio
    async def test_ensure_scope_does_not_overwrite_existing(self):
        """Test ensure_scope doesn't overwrite existing state."""
        backend = InMemoryStorageBackend()
        scope = "existing_scope"

        # Set initial state
        initial_state = {"existing": True, "counter": 5}
        await backend.set(scope, initial_state)

        # Ensure scope with different factory
        def new_factory():
            return {"new": True, "counter": 0}

        await backend.ensure_scope(scope, new_factory)

        # Should still have original state
        async with backend.get(scope) as value:
            assert value == initial_state

    @pytest.mark.asyncio
    async def test_ensure_scope_with_object_state(self):
        """Test ensure_scope with custom object state."""
        backend = InMemoryStorageBackend()
        scope = "object_scope"

        def state_factory():
            return TestState(name="test_object", counter=10)

        await backend.ensure_scope(scope, state_factory)

        async with backend.get(scope) as value:
            assert isinstance(value, TestState)
            assert value.name == "test_object"
            assert value.counter == 10
            assert value.active is True

    @pytest.mark.asyncio
    async def test_ensure_scope_with_complex_factory(self):
        """Test ensure_scope with complex factory logic."""
        backend = InMemoryStorageBackend()
        scope = "complex_scope"

        def complex_factory():
            return {
                "metadata": {"created_at": "2024-01-01", "version": "1.0"},
                "counters": {"requests": 0, "errors": 0},
                "flags": {"active": True, "debug": False},
            }

        await backend.ensure_scope(scope, complex_factory)

        async with backend.get(scope) as value:
            assert "metadata" in value
            assert "counters" in value
            assert "flags" in value
            assert value["metadata"]["version"] == "1.0"
            assert value["counters"]["requests"] == 0


class TestInMemoryStorageBackendReset:
    """Test reset functionality."""

    @pytest.mark.asyncio
    async def test_reset_existing_scope(self):
        """Test reset replaces existing state."""
        backend = InMemoryStorageBackend()
        scope = "reset_scope"

        # Set initial state
        await backend.set(scope, {"old": "data", "counter": 5})

        # Reset with new factory
        def new_factory():
            return {"new": "data", "counter": 0}

        await backend.reset(scope, new_factory)

        # Should have new state
        async with backend.get(scope) as value:
            assert value == {"new": "data", "counter": 0}

    @pytest.mark.asyncio
    async def test_reset_nonexistent_scope(self):
        """Test reset creates state for non-existent scope."""
        backend = InMemoryStorageBackend()
        scope = "new_reset_scope"

        def factory():
            return {"created_by": "reset"}

        await backend.reset(scope, factory)

        async with backend.get(scope) as value:
            assert value == {"created_by": "reset"}

    @pytest.mark.asyncio
    async def test_reset_with_object_state(self):
        """Test reset with custom object state."""
        backend = InMemoryStorageBackend()
        scope = "object_reset_scope"

        # Initial object state
        await backend.set(scope, TestState(name="old", counter=10))

        # Reset with new object
        def new_factory():
            return TestState(name="new", counter=0, active=False)

        await backend.reset(scope, new_factory)

        async with backend.get(scope) as value:
            assert isinstance(value, TestState)
            assert value.name == "new"
            assert value.counter == 0
            assert value.active is False


class TestInMemoryStorageBackendConcurrency:
    """Test concurrent access to InMemoryStorageBackend."""

    @pytest.mark.asyncio
    async def test_concurrent_set_operations(self):
        """Test concurrent set operations are safe."""
        backend = InMemoryStorageBackend()

        async def set_value(scope, value):
            await backend.set(scope, value)

        # Run concurrent set operations
        tasks = [set_value(f"scope_{i}", {"value": i}) for i in range(10)]

        await asyncio.gather(*tasks)

        # Verify all values were set correctly
        for i in range(10):
            async with backend.get(f"scope_{i}") as value:
                assert value == {"value": i}

    @pytest.mark.asyncio
    async def test_concurrent_ensure_scope_operations(self):
        """Test concurrent ensure_scope operations are safe."""
        backend = InMemoryStorageBackend()
        scope = "concurrent_scope"

        call_count = 0

        def counting_factory():
            nonlocal call_count
            call_count += 1
            return {"factory_calls": call_count}

        # Run multiple ensure_scope operations concurrently
        tasks = [backend.ensure_scope(scope, counting_factory) for _ in range(5)]

        await asyncio.gather(*tasks)

        # Factory should only be called once due to locking
        async with backend.get(scope) as value:
            assert value["factory_calls"] == 1

    @pytest.mark.asyncio
    async def test_concurrent_get_and_modify_operations(self):
        """Test concurrent get operations with modifications."""
        backend = InMemoryStorageBackend()
        scope = "modify_scope"

        # Initialize state
        await backend.set(scope, {"counter": 0})

        async def increment_counter():
            async with backend.get(scope) as state:
                if state:
                    state["counter"] += 1

        # Run concurrent increments
        tasks = [increment_counter() for _ in range(10)]
        await asyncio.gather(*tasks)

        # Final counter should be 10
        async with backend.get(scope) as value:
            assert value["counter"] == 10

    @pytest.mark.asyncio
    async def test_concurrent_reset_full_operations(self):
        """Test concurrent reset_full operations."""
        backend = InMemoryStorageBackend()

        # Set some initial data
        for i in range(5):
            await backend.set(f"scope_{i}", {"data": i})

        # Run concurrent reset_full operations
        tasks = [backend.reset_full() for _ in range(3)]
        await asyncio.gather(*tasks)

        # All data should be cleared
        assert len(backend.data) == 0

        for i in range(5):
            async with backend.get(f"scope_{i}") as value:
                assert value is None


class TestInMemoryStorageBackendEdgeCases:
    """Test edge cases and boundary conditions."""

    @pytest.mark.asyncio
    async def test_backend_with_none_values(self):
        """Test backend handles None values correctly."""
        backend = InMemoryStorageBackend()
        scope = "none_scope"

        # Set None value
        await backend.set(scope, None)

        # Should be able to retrieve None
        async with backend.get(scope) as value:
            assert value is None

        # But scope should exist
        assert scope in backend.data

    @pytest.mark.asyncio
    async def test_backend_with_complex_scope_keys(self):
        """Test backend with complex scope keys."""
        backend = InMemoryStorageBackend()

        # Various scope key types
        scopes = [
            "string_scope",
            42,
            ("tuple", "scope"),
            frozenset(["frozen", "set"]),
        ]

        for i, scope in enumerate(scopes):
            await backend.set(scope, {"scope_index": i})

        # Verify all can be retrieved
        for i, scope in enumerate(scopes):
            async with backend.get(scope) as value:
                assert value == {"scope_index": i}

    @pytest.mark.asyncio
    async def test_backend_with_large_state_objects(self):
        """Test backend with large state objects."""
        backend = InMemoryStorageBackend()
        scope = "large_scope"

        # Create large state object
        large_state = {
            "data": list(range(1000)),
            "metadata": {f"key_{i}": f"value_{i}" for i in range(100)},
            "nested": {"deep": {"structure": {"with": {"many": "levels"}}}},
        }

        await backend.set(scope, large_state)

        async with backend.get(scope) as value:
            assert len(value["data"]) == 1000
            assert len(value["metadata"]) == 100
            assert value["nested"]["deep"]["structure"]["with"]["many"] == "levels"

    @pytest.mark.asyncio
    async def test_backend_factory_exceptions(self):
        """Test backend behavior when factory raises exceptions."""
        backend = InMemoryStorageBackend()
        scope = "error_scope"

        def failing_factory():
            raise ValueError("Factory failed")

        # ensure_scope should propagate the exception
        with pytest.raises(ValueError, match="Factory failed"):
            await backend.ensure_scope(scope, failing_factory)

        # reset should also propagate the exception
        with pytest.raises(ValueError, match="Factory failed"):
            await backend.reset(scope, failing_factory)

    @pytest.mark.asyncio
    async def test_backend_state_mutation_persistence(self):
        """Test that state mutations persist correctly."""
        backend = InMemoryStorageBackend()
        scope = "mutation_scope"

        # Set mutable state
        initial_state = {"items": [1, 2, 3], "metadata": {"count": 3}}
        await backend.set(scope, initial_state)

        # Modify state through get context
        async with backend.get(scope) as state:
            state["items"].append(4)
            state["metadata"]["count"] = 4

        # Verify mutations persisted
        async with backend.get(scope) as state:
            assert state["items"] == [1, 2, 3, 4]
            assert state["metadata"]["count"] == 4


class TestInMemoryStorageBackendTypeCompatibility:
    """Test type compatibility and generic behavior."""

    @pytest.mark.asyncio
    async def test_backend_with_dict_state_type(self):
        """Test backend with Dict state type."""
        backend: InMemoryStorageBackend[Dict[str, Any]] = InMemoryStorageBackend()
        scope = "dict_scope"

        state = {"key": "value", "number": 42}
        await backend.set(scope, state)

        async with backend.get(scope) as retrieved:
            assert isinstance(retrieved, dict)
            assert retrieved["key"] == "value"
            assert retrieved["number"] == 42

    @pytest.mark.asyncio
    async def test_backend_with_custom_object_state_type(self):
        """Test backend with custom object state type."""
        backend: InMemoryStorageBackend[TestState] = InMemoryStorageBackend()
        scope = "object_scope"

        state = TestState(name="test", counter=5, active=True)
        await backend.set(scope, state)

        async with backend.get(scope) as retrieved:
            assert isinstance(retrieved, TestState)
            assert retrieved.name == "test"
            assert retrieved.counter == 5
            assert retrieved.active is True

    @pytest.mark.asyncio
    async def test_backend_with_mixed_state_types(self):
        """Test backend can handle different state types in different scopes."""
        backend = InMemoryStorageBackend()

        # Set different types in different scopes
        await backend.set("dict_scope", {"type": "dict"})
        await backend.set("object_scope", TestState(name="object"))
        await backend.set("list_scope", [1, 2, 3])
        await backend.set("string_scope", "string_value")

        # Verify all types preserved
        async with backend.get("dict_scope") as value:
            assert isinstance(value, dict)
            assert value["type"] == "dict"

        async with backend.get("object_scope") as value:
            assert isinstance(value, TestState)
            assert value.name == "object"

        async with backend.get("list_scope") as value:
            assert isinstance(value, list)
            assert value == [1, 2, 3]

        async with backend.get("string_scope") as value:
            assert isinstance(value, str)
            assert value == "string_value"
