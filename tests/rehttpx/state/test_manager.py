"""Comprehensive tests for state manager functionality."""

import pytest
from dataclasses import dataclass
from typing import Dict
from unittest.mock import Mock, AsyncMock

from rehttpx.state.manager import (
    ScopedState,
    StateScopeType,
    StateScope,
)
from rehttpx.state.backend.in_memory import InMemoryStorageBackend
from rehttpx.state.backend.interface import StorageBackendProtocol
from rehttpx.middleware.context import RequestContext
from rehttpx.request import Request
from rehttpx import ReClient


@dataclass
class TestCounterState:
    """Test state object for counter operations."""

    requests: int = 0
    errors: int = 0
    active: bool = True


class TestStateScopeType:
    """Test StateScopeType enum."""

    def test_state_scope_type_values(self):
        """Test that all expected scope types are defined."""
        expected_types = [
            "GLOBAL",
            "CLIENT_CLASS",
            "CLIENT",
            "HOST",
            "ENDPOINT",
            "REQUEST",
        ]

        for scope_type in expected_types:
            assert hasattr(StateScopeType, scope_type)

        # Test enum values
        assert StateScopeType.GLOBAL.value == "global"
        assert StateScopeType.CLIENT_CLASS.value == "client_class"
        assert StateScopeType.CLIENT.value == "client"
        assert StateScopeType.HOST.value == "host"
        assert StateScopeType.ENDPOINT.value == "endpoint"
        assert StateScopeType.REQUEST.value == "request"


class TestStateScope:
    """Test StateScope dataclass functionality."""

    def test_state_scope_creation(self):
        """Test creating StateScope instances."""
        scope = StateScope(type=StateScopeType.GLOBAL, key="global")

        assert scope.type == StateScopeType.GLOBAL
        assert scope.key == "global"
        assert isinstance(scope, StateScope)

    def test_state_scope_frozen(self):
        """Test that StateScope is frozen (immutable)."""
        scope = StateScope(type=StateScopeType.GLOBAL, key="global")

        # Should not be able to modify
        with pytest.raises(AttributeError):
            scope.type = StateScopeType.CLIENT

        with pytest.raises(AttributeError):
            scope.key = "modified"

    def test_state_scope_equality(self):
        """Test StateScope equality comparison."""
        scope1 = StateScope(type=StateScopeType.HOST, key="example.com")
        scope2 = StateScope(type=StateScopeType.HOST, key="example.com")
        scope3 = StateScope(type=StateScopeType.HOST, key="other.com")

        assert scope1 == scope2
        assert scope1 != scope3
        assert hash(scope1) == hash(scope2)
        assert hash(scope1) != hash(scope3)

    def test_state_scope_from_context_global(self):
        """Test creating global scope from context."""
        client = ReClient()
        request = Request(method="GET", url="https://example.com/test")
        context = RequestContext(client=client, request=request)

        scope = StateScope.from_context(StateScopeType.GLOBAL, context)

        assert scope.type == StateScopeType.GLOBAL
        assert scope.key == "global"

    def test_state_scope_from_context_client_class(self):
        """Test creating client class scope from context."""
        client = ReClient()
        request = Request(method="GET", url="https://example.com/test")
        context = RequestContext(client=client, request=request)

        scope = StateScope.from_context(StateScopeType.CLIENT_CLASS, context)

        assert scope.type == StateScopeType.CLIENT_CLASS
        assert scope.key == ReClient

    def test_state_scope_from_context_client(self):
        """Test creating client scope from context."""
        client = ReClient()
        request = Request(method="GET", url="https://example.com/test")
        context = RequestContext(client=client, request=request)

        scope = StateScope.from_context(StateScopeType.CLIENT, context)

        assert scope.type == StateScopeType.CLIENT
        assert scope.key == client.id

    def test_state_scope_from_context_host(self):
        """Test creating host scope from context."""
        client = ReClient()
        request = Request(method="GET", url="https://api.example.com/users")
        context = RequestContext(client=client, request=request)

        scope = StateScope.from_context(StateScopeType.HOST, context)

        assert scope.type == StateScopeType.HOST
        assert scope.key == "api.example.com"

    def test_state_scope_from_context_endpoint(self):
        """Test creating endpoint scope from context."""
        client = ReClient()
        request = Request(method="POST", url="https://api.example.com/users/create")
        context = RequestContext(client=client, request=request)

        scope = StateScope.from_context(StateScopeType.ENDPOINT, context)

        assert scope.type == StateScopeType.ENDPOINT
        assert scope.key == "POST api.example.com/users/create"

    def test_state_scope_from_context_request(self):
        """Test creating request scope from context."""
        client = ReClient()
        request = Request(method="GET", url="https://example.com/test")
        context = RequestContext(client=client, request=request)

        scope = StateScope.from_context(StateScopeType.REQUEST, context)

        assert scope.type == StateScopeType.REQUEST
        assert scope.key == str(request.id)

    def test_state_scope_from_context_invalid_scope(self):
        """Test creating scope with invalid scope type raises error."""
        client = ReClient()
        request = Request(method="GET", url="https://example.com/test")
        context = RequestContext(client=client, request=request)

        # Create a fake enum value
        class FakeScope:
            pass

        fake_scope = FakeScope()

        with pytest.raises(ValueError, match="Invalid scope"):
            StateScope.from_context(fake_scope, context)


class TestScopedStateInitialization:
    """Test ScopedState initialization."""

    def test_scoped_state_default_initialization(self):
        """Test ScopedState initializes with default backend."""
        state = ScopedState()

        assert isinstance(state.backend, InMemoryStorageBackend)

    def test_scoped_state_custom_backend_initialization(self):
        """Test ScopedState initializes with custom backend."""
        custom_backend = InMemoryStorageBackend()
        state = ScopedState(backend=custom_backend)

        assert state.backend is custom_backend

    def test_scoped_state_generic_type_hint(self):
        """Test ScopedState with generic type hints."""
        state: ScopedState[Dict[str, int]] = ScopedState()

        assert isinstance(state.backend, StorageBackendProtocol)


class TestScopedStateBasicOperations:
    """Test basic ScopedState operations."""

    @pytest.fixture
    def scoped_state(self):
        """Create a ScopedState instance for testing."""
        return ScopedState()

    @pytest.fixture
    def test_scope(self):
        """Create a test scope."""
        return StateScope(type=StateScopeType.GLOBAL, key="test")

    @pytest.mark.asyncio
    async def test_ensure_scope_creates_state(self, scoped_state, test_scope):
        """Test ensure_scope creates state when missing."""

        def state_factory():
            return {"counter": 0, "active": True}

        await scoped_state.ensure_scope(test_scope, state_factory)

        # State should be created
        async with scoped_state.get(test_scope) as state:
            assert state == {"counter": 0, "active": True}

    @pytest.mark.asyncio
    async def test_set_and_get_state(self, scoped_state, test_scope):
        """Test setting and getting state."""
        test_value = {"data": "test", "count": 42}

        await scoped_state.set(test_scope, test_value)

        async with scoped_state.get(test_scope) as state:
            assert state == test_value

    @pytest.mark.asyncio
    async def test_get_nonexistent_state_raises_error(self, scoped_state):
        """Test getting non-existent state raises ValueError."""
        nonexistent_scope = StateScope(type=StateScopeType.HOST, key="nonexistent.com")

        with pytest.raises(ValueError, match="State not found for scope"):
            async with scoped_state.get(nonexistent_scope):
                pass

    @pytest.mark.asyncio
    async def test_delete_state(self, scoped_state, test_scope):
        """Test deleting state."""
        # Set state first
        await scoped_state.set(test_scope, {"to_delete": True})

        # Delete it
        await scoped_state.delete(test_scope)

        # Should be gone
        with pytest.raises(ValueError, match="State not found"):
            async with scoped_state.get(test_scope):
                pass

    @pytest.mark.asyncio
    async def test_reset_state(self, scoped_state, test_scope):
        """Test resetting state with new factory."""
        # Set initial state
        await scoped_state.set(test_scope, {"old": "data"})

        # Reset with new factory
        def new_factory():
            return {"new": "data", "reset": True}

        await scoped_state.reset(test_scope, new_factory)

        # Should have new state
        async with scoped_state.get(test_scope) as state:
            assert state == {"new": "data", "reset": True}

    @pytest.mark.asyncio
    async def test_reset_full_clears_all_state(self, scoped_state):
        """Test reset_full clears all state."""
        # Set multiple states
        scope1 = StateScope(type=StateScopeType.HOST, key="host1.com")
        scope2 = StateScope(type=StateScopeType.HOST, key="host2.com")

        await scoped_state.set(scope1, {"host": 1})
        await scoped_state.set(scope2, {"host": 2})

        # Reset all
        await scoped_state.reset_full()

        # All should be gone
        with pytest.raises(ValueError):
            async with scoped_state.get(scope1):
                pass

        with pytest.raises(ValueError):
            async with scoped_state.get(scope2):
                pass


class TestScopedStateIncrementDecrement:
    """Test increment and decrement operations."""

    @pytest.fixture
    def scoped_state(self):
        """Create a ScopedState instance for testing."""
        return ScopedState()

    @pytest.fixture
    def test_scope(self):
        """Create a test scope."""
        return StateScope(type=StateScopeType.GLOBAL, key="counter_test")

    @pytest.mark.asyncio
    async def test_increment_dict_state_new_key(self, scoped_state, test_scope):
        """Test incrementing a new key in dict state."""
        # Initialize dict state
        await scoped_state.set(test_scope, {})

        # Increment new key
        result = await scoped_state.increment(test_scope, "counter")

        assert result == 1

        # Verify state was updated
        async with scoped_state.get(test_scope) as state:
            assert state["counter"] == 1

    @pytest.mark.asyncio
    async def test_increment_dict_state_existing_key(self, scoped_state, test_scope):
        """Test incrementing an existing key in dict state."""
        # Initialize dict state with existing counter
        await scoped_state.set(test_scope, {"counter": 5})

        # Increment existing key
        result = await scoped_state.increment(test_scope, "counter")

        assert result == 6

        # Verify state was updated
        async with scoped_state.get(test_scope) as state:
            assert state["counter"] == 6

    @pytest.mark.asyncio
    async def test_decrement_dict_state_new_key(self, scoped_state, test_scope):
        """Test decrementing a new key in dict state."""
        # Initialize dict state
        await scoped_state.set(test_scope, {})

        # Decrement new key (should start at 0)
        result = await scoped_state.decrement(test_scope, "counter")

        assert result == -1

        # Verify state was updated
        async with scoped_state.get(test_scope) as state:
            assert state["counter"] == -1

    @pytest.mark.asyncio
    async def test_decrement_dict_state_existing_key(self, scoped_state, test_scope):
        """Test decrementing an existing key in dict state."""
        # Initialize dict state with existing counter
        await scoped_state.set(test_scope, {"counter": 10})

        # Decrement existing key
        result = await scoped_state.decrement(test_scope, "counter")

        assert result == 9

        # Verify state was updated
        async with scoped_state.get(test_scope) as state:
            assert state["counter"] == 9

    @pytest.mark.asyncio
    async def test_increment_object_state_attribute(self, scoped_state, test_scope):
        """Test incrementing object attribute."""
        # Initialize object state
        counter_state = TestCounterState(requests=5)
        await scoped_state.set(test_scope, counter_state)

        # Increment attribute
        result = await scoped_state.increment(test_scope, "requests")

        assert result == 6

        # Verify state was updated
        async with scoped_state.get(test_scope) as state:
            assert state.requests == 6

    @pytest.mark.asyncio
    async def test_decrement_object_state_attribute(self, scoped_state, test_scope):
        """Test decrementing object attribute."""
        # Initialize object state
        counter_state = TestCounterState(errors=3)
        await scoped_state.set(test_scope, counter_state)

        # Decrement attribute
        result = await scoped_state.decrement(test_scope, "errors")

        assert result == 2

        # Verify state was updated
        async with scoped_state.get(test_scope) as state:
            assert state.errors == 2

    @pytest.mark.asyncio
    async def test_increment_nonexistent_object_attribute_raises_error(
        self, scoped_state, test_scope
    ):
        """Test incrementing non-existent object attribute raises error."""
        # Initialize object state
        counter_state = TestCounterState()
        await scoped_state.set(test_scope, counter_state)

        # Try to increment non-existent attribute
        with pytest.raises(ValueError, match="Key nonexistent not found in state"):
            await scoped_state.increment(test_scope, "nonexistent")

    @pytest.mark.asyncio
    async def test_increment_unsupported_state_type_raises_error(
        self, scoped_state, test_scope
    ):
        """Test incrementing unsupported state type raises error."""
        # Set string state (not dict or object with attributes)
        await scoped_state.set(test_scope, "string_state")

        # Try to increment
        with pytest.raises(ValueError, match="Key test not found in state"):
            await scoped_state.increment(test_scope, "test")


class TestScopedStateWithDifferentScopeTypes:
    """Test ScopedState with different scope types."""

    @pytest.fixture
    def scoped_state(self):
        """Create a ScopedState instance for testing."""
        return ScopedState()

    @pytest.fixture
    def context(self):
        """Create a test RequestContext."""
        client = ReClient()
        request = Request(method="GET", url="https://api.example.com/users")
        return RequestContext(client=client, request=request)

    @pytest.mark.asyncio
    async def test_different_scope_types_isolated(self, scoped_state, context):
        """Test that different scope types maintain separate state."""
        # Create different scopes from same context
        global_scope = StateScope.from_context(StateScopeType.GLOBAL, context)
        host_scope = StateScope.from_context(StateScopeType.HOST, context)
        client_scope = StateScope.from_context(StateScopeType.CLIENT, context)

        # Set different values for each scope
        await scoped_state.set(global_scope, {"type": "global"})
        await scoped_state.set(host_scope, {"type": "host"})
        await scoped_state.set(client_scope, {"type": "client"})

        # Verify each scope maintains its own state
        async with scoped_state.get(global_scope) as state:
            assert state["type"] == "global"

        async with scoped_state.get(host_scope) as state:
            assert state["type"] == "host"

        async with scoped_state.get(client_scope) as state:
            assert state["type"] == "client"

    @pytest.mark.asyncio
    async def test_same_scope_type_different_keys_isolated(self, scoped_state):
        """Test that same scope type with different keys maintain separate state."""
        # Create host scopes for different hosts
        host1_scope = StateScope(type=StateScopeType.HOST, key="host1.com")
        host2_scope = StateScope(type=StateScopeType.HOST, key="host2.com")

        # Set different values
        await scoped_state.set(host1_scope, {"host": "host1.com", "requests": 10})
        await scoped_state.set(host2_scope, {"host": "host2.com", "requests": 5})

        # Verify isolation
        async with scoped_state.get(host1_scope) as state:
            assert state["host"] == "host1.com"
            assert state["requests"] == 10

        async with scoped_state.get(host2_scope) as state:
            assert state["host"] == "host2.com"
            assert state["requests"] == 5

    @pytest.mark.asyncio
    async def test_endpoint_scope_differentiation(self, scoped_state):
        """Test that endpoint scopes differentiate by method and path."""
        # Create different endpoint scopes
        get_users_scope = StateScope(
            type=StateScopeType.ENDPOINT, key="GET api.example.com/users"
        )
        post_users_scope = StateScope(
            type=StateScopeType.ENDPOINT, key="POST api.example.com/users"
        )
        get_posts_scope = StateScope(
            type=StateScopeType.ENDPOINT, key="GET api.example.com/posts"
        )

        # Set different values
        await scoped_state.set(get_users_scope, {"endpoint": "GET users", "calls": 15})
        await scoped_state.set(post_users_scope, {"endpoint": "POST users", "calls": 3})
        await scoped_state.set(get_posts_scope, {"endpoint": "GET posts", "calls": 8})

        # Verify each endpoint maintains separate state
        async with scoped_state.get(get_users_scope) as state:
            assert state["endpoint"] == "GET users"
            assert state["calls"] == 15

        async with scoped_state.get(post_users_scope) as state:
            assert state["endpoint"] == "POST users"
            assert state["calls"] == 3

        async with scoped_state.get(get_posts_scope) as state:
            assert state["endpoint"] == "GET posts"
            assert state["calls"] == 8


class TestScopedStateCustomBackend:
    """Test ScopedState with custom backend implementations."""

    def test_scoped_state_with_mock_backend(self):
        """Test ScopedState delegates to custom backend correctly."""
        # Create mock backend
        mock_backend = Mock(spec=StorageBackendProtocol)
        mock_backend.get = AsyncMock()
        mock_backend.set = AsyncMock()
        mock_backend.delete = AsyncMock()
        mock_backend.reset = AsyncMock()
        mock_backend.reset_full = AsyncMock()
        mock_backend.ensure_scope = AsyncMock()

        # Create ScopedState with mock backend
        scoped_state = ScopedState(backend=mock_backend)

        assert scoped_state.backend is mock_backend

    @pytest.mark.asyncio
    async def test_scoped_state_delegates_ensure_scope(self):
        """Test that ScopedState delegates ensure_scope to backend."""
        mock_backend = Mock(spec=StorageBackendProtocol)
        mock_backend.ensure_scope = AsyncMock()

        scoped_state = ScopedState(backend=mock_backend)
        scope = StateScope(type=StateScopeType.GLOBAL, key="test")

        def factory():
            return {"test": True}

        await scoped_state.ensure_scope(scope, factory)

        mock_backend.ensure_scope.assert_called_once_with(scope, factory)

    @pytest.mark.asyncio
    async def test_scoped_state_delegates_set(self):
        """Test that ScopedState delegates set to backend."""
        mock_backend = Mock(spec=StorageBackendProtocol)
        mock_backend.set = AsyncMock()

        scoped_state = ScopedState(backend=mock_backend)
        scope = StateScope(type=StateScopeType.GLOBAL, key="test")
        value = {"test": "value"}

        await scoped_state.set(scope, value)

        mock_backend.set.assert_called_once_with(scope, value)

    @pytest.mark.asyncio
    async def test_scoped_state_delegates_delete(self):
        """Test that ScopedState delegates delete to backend."""
        mock_backend = Mock(spec=StorageBackendProtocol)
        mock_backend.delete = AsyncMock()

        scoped_state = ScopedState(backend=mock_backend)
        scope = StateScope(type=StateScopeType.GLOBAL, key="test")

        await scoped_state.delete(scope)

        mock_backend.delete.assert_called_once_with(scope)

    @pytest.mark.asyncio
    async def test_scoped_state_delegates_reset(self):
        """Test that ScopedState delegates reset to backend."""
        mock_backend = Mock(spec=StorageBackendProtocol)
        mock_backend.reset = AsyncMock()

        scoped_state = ScopedState(backend=mock_backend)
        scope = StateScope(type=StateScopeType.GLOBAL, key="test")

        def factory():
            return {"reset": True}

        await scoped_state.reset(scope, factory)

        mock_backend.reset.assert_called_once_with(scope, factory)

    @pytest.mark.asyncio
    async def test_scoped_state_delegates_reset_full(self):
        """Test that ScopedState delegates reset_full to backend."""
        mock_backend = Mock(spec=StorageBackendProtocol)
        mock_backend.reset_full = AsyncMock()

        scoped_state = ScopedState(backend=mock_backend)

        await scoped_state.reset_full()

        mock_backend.reset_full.assert_called_once()


class TestScopedStateIntegrationScenarios:
    """Test ScopedState in realistic integration scenarios."""

    @pytest.fixture
    def scoped_state(self):
        """Create a ScopedState instance for testing."""
        return ScopedState()

    @pytest.mark.asyncio
    async def test_rate_limiting_per_host_scenario(self, scoped_state):
        """Test using ScopedState for per-host rate limiting."""
        # Setup rate limit state for different hosts
        host1_scope = StateScope(type=StateScopeType.HOST, key="api1.example.com")
        host2_scope = StateScope(type=StateScopeType.HOST, key="api2.example.com")

        def rate_limit_factory():
            return {"requests": 0, "limit": 100, "window_start": 1640995200}

        # Initialize rate limit state for both hosts
        await scoped_state.ensure_scope(host1_scope, rate_limit_factory)
        await scoped_state.ensure_scope(host2_scope, rate_limit_factory)

        # Simulate requests to different hosts
        for _ in range(5):
            await scoped_state.increment(host1_scope, "requests")

        for _ in range(3):
            await scoped_state.increment(host2_scope, "requests")

        # Verify separate rate limiting
        async with scoped_state.get(host1_scope) as state:
            assert state["requests"] == 5

        async with scoped_state.get(host2_scope) as state:
            assert state["requests"] == 3

    @pytest.mark.asyncio
    async def test_request_tracking_per_endpoint_scenario(self, scoped_state):
        """Test using ScopedState for per-endpoint request tracking."""
        # Setup different endpoints
        get_users_scope = StateScope(
            type=StateScopeType.ENDPOINT, key="GET api.example.com/users"
        )
        post_users_scope = StateScope(
            type=StateScopeType.ENDPOINT, key="POST api.example.com/users"
        )
        get_posts_scope = StateScope(
            type=StateScopeType.ENDPOINT, key="GET api.example.com/posts"
        )

        def tracking_factory():
            return {"total_requests": 0, "successful": 0, "errors": 0}

        # Initialize tracking for all endpoints
        for scope in [get_users_scope, post_users_scope, get_posts_scope]:
            await scoped_state.ensure_scope(scope, tracking_factory)

        # Simulate different request patterns
        # GET /users: 10 total, 8 successful, 2 errors
        for _ in range(10):
            await scoped_state.increment(get_users_scope, "total_requests")
        for _ in range(8):
            await scoped_state.increment(get_users_scope, "successful")
        for _ in range(2):
            await scoped_state.increment(get_users_scope, "errors")

        # POST /users: 3 total, 3 successful, 0 errors
        for _ in range(3):
            await scoped_state.increment(post_users_scope, "total_requests")
            await scoped_state.increment(post_users_scope, "successful")

        # GET /posts: 5 total, 4 successful, 1 error
        for _ in range(5):
            await scoped_state.increment(get_posts_scope, "total_requests")
        for _ in range(4):
            await scoped_state.increment(get_posts_scope, "successful")
        for _ in range(1):
            await scoped_state.increment(get_posts_scope, "errors")

        # Verify tracking results
        async with scoped_state.get(get_users_scope) as state:
            assert state["total_requests"] == 10
            assert state["successful"] == 8
            assert state["errors"] == 2

        async with scoped_state.get(post_users_scope) as state:
            assert state["total_requests"] == 3
            assert state["successful"] == 3
            assert state["errors"] == 0

        async with scoped_state.get(get_posts_scope) as state:
            assert state["total_requests"] == 5
            assert state["successful"] == 4
            assert state["errors"] == 1

    @pytest.mark.asyncio
    async def test_global_statistics_scenario(self, scoped_state):
        """Test using ScopedState for global application statistics."""
        global_scope = StateScope(type=StateScopeType.GLOBAL, key="global")

        def stats_factory():
            return {
                "total_requests": 0,
                "total_bytes_sent": 0,
                "total_bytes_received": 0,
                "uptime_start": 1640995200,
            }

        # Initialize global stats
        await scoped_state.ensure_scope(global_scope, stats_factory)

        # Simulate application activity
        await scoped_state.increment(global_scope, "total_requests")

        # Update bytes (simulate adding specific amounts)
        async with scoped_state.get(global_scope) as state:
            state["total_bytes_sent"] += 1024
            state["total_bytes_received"] += 2048

        await scoped_state.increment(global_scope, "total_requests")

        async with scoped_state.get(global_scope) as state:
            state["total_bytes_sent"] += 512
            state["total_bytes_received"] += 1536

        # Verify global statistics
        async with scoped_state.get(global_scope) as state:
            assert state["total_requests"] == 2
            assert state["total_bytes_sent"] == 1536  # 1024 + 512
            assert state["total_bytes_received"] == 3584  # 2048 + 1536
            assert state["uptime_start"] == 1640995200
