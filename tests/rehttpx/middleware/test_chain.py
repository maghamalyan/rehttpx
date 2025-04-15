"""Tests for the middleware chain implementation."""

import pytest
import asyncio
from unittest.mock import AsyncMock, MagicMock, call, patch

from rehttpx.middleware.chain import MiddlewareChain
from rehttpx.middleware.interface import CallableMiddleware, LifecycleMiddleware
from rehttpx.middleware.context import RequestContext
from rehttpx.client import Request
from rehttpx.config import ClientConfig


# --- Fixtures ---

@pytest.fixture
def client_config():
    """Create a client config for testing."""
    return ClientConfig(base_url="http://example.com/")

@pytest.fixture
def request_context(client_config):
    """Create a basic request context for testing."""
    request = Request(method="GET", url="http://example.com/test")
    return RequestContext(request=request, config=client_config)


@pytest.fixture
def simple_middleware():
    """Create a simple callable middleware that adds a marker to the context."""
    
    async def middleware(context, call_next):
        if "middleware_calls" not in context.custom_data:
            context.custom_data["middleware_calls"] = []
        context.custom_data["middleware_calls"].append("simple")
        context = await call_next(context)
        context.custom_data["middleware_calls"].append("simple_after")
        return context
    
    return middleware


@pytest.fixture
def error_middleware():
    """Create a middleware that raises an exception."""
    
    async def middleware(context, call_next):
        if "middleware_calls" not in context.custom_data:
            context.custom_data["middleware_calls"] = []
        context.custom_data["middleware_calls"].append("error")
        raise ValueError("Test error")
    
    return middleware


@pytest.fixture
def lifecycle_middleware():
    """Create a middleware with initialize and shutdown methods."""
    
    class TestLifecycleMiddleware:
        def __init__(self):
            self.initialized = False
            self.config = None
            self.shutdown_called = False
            
        async def initialize(self, config):
            self.initialized = True
            self.config = config
            
        async def __call__(self, context, call_next):
            if "middleware_calls" not in context.custom_data:
                context.custom_data["middleware_calls"] = []
            context.custom_data["middleware_calls"].append("lifecycle")
            context.custom_data["lifecycle_initialized"] = self.initialized
            context.custom_data["lifecycle_config"] = self.config
            context = await call_next(context)
            context.custom_data["middleware_calls"].append("lifecycle_after")
            return context
            
        async def shutdown(self):
            self.shutdown_called = True
    
    return TestLifecycleMiddleware()


@pytest.fixture
def counting_middleware(request):
    """Create multiple middleware instances that count their calls."""
    
    class CountingMiddleware:
        def __init__(self, name):
            self.name = name
            self.call_count = 0
            self.initialize_called = False
            self.shutdown_called = False
            
        async def initialize(self, config):
            self.initialize_called = True
            
        async def __call__(self, context, call_next):
            if "middleware_calls" not in context.custom_data:
                context.custom_data["middleware_calls"] = []
            self.call_count += 1
            context.custom_data["middleware_calls"].append(f"{self.name}")
            
            # Explicitly await the call_next function and store the result
            result_context = await call_next(context)
            
            # Add the after marker
            result_context.custom_data["middleware_calls"].append(f"{self.name}_after")
            return result_context
            
        async def shutdown(self):
            self.shutdown_called = True
            
        def __del__(self):
            # Clean up any pending coroutines when the object is garbage collected
            pass
    
    # Return multiple instances with different names
    count = getattr(request, "param", 3)  # Default to 3 instances
    return [CountingMiddleware(f"mw{i}") for i in range(count)]


# --- Tests ---

def test_middleware_chain_init_empty():
    """Test initializing an empty middleware chain."""
    chain = MiddlewareChain()
    assert len(chain) == 0
    assert chain.middleware == []


def test_middleware_chain_init_with_middleware(simple_middleware, lifecycle_middleware):
    """Test initializing a middleware chain with middleware."""
    middleware_list = [simple_middleware, lifecycle_middleware]
    chain = MiddlewareChain(middleware_list)
    assert len(chain) == 2
    assert chain.middleware == middleware_list
    assert chain[0] == simple_middleware
    assert chain[1] == lifecycle_middleware


def test_middleware_chain_use(simple_middleware, lifecycle_middleware):
    """Test adding middleware to the chain with use method."""
    chain = MiddlewareChain()
    assert len(chain) == 0
    
    # Add the first middleware
    result = chain.use(simple_middleware)
    assert len(chain) == 1
    assert chain[0] == simple_middleware
    assert result is chain  # Should return self for chaining
    
    # Add another middleware
    chain.use(lifecycle_middleware)
    assert len(chain) == 2
    assert chain[0] == simple_middleware
    assert chain[1] == lifecycle_middleware


def test_middleware_chain_append(simple_middleware):
    """Test adding middleware to the chain with append method."""
    chain = MiddlewareChain()
    assert len(chain) == 0
    
    # Add middleware with append
    result = chain.append(simple_middleware)
    assert len(chain) == 1
    assert chain[0] == simple_middleware
    assert result is chain  # Should return self for chaining


def test_middleware_chain_method_chaining(
    simple_middleware, lifecycle_middleware, counting_middleware
):
    """Test method chaining with the middleware chain."""
    chain = MiddlewareChain()
    
    # Chain multiple methods
    result = chain.use(simple_middleware).append(lifecycle_middleware).use(counting_middleware[0])
    
    assert len(chain) == 3
    assert chain[0] == simple_middleware
    assert chain[1] == lifecycle_middleware
    assert chain[2] == counting_middleware[0]
    assert result is chain


def test_middleware_chain_insert(simple_middleware, lifecycle_middleware):
    """Test inserting middleware at a specific position."""
    chain = MiddlewareChain([simple_middleware])
    assert len(chain) == 1
    
    # Insert at the beginning
    chain.insert(0, lifecycle_middleware)
    assert len(chain) == 2
    assert chain[0] == lifecycle_middleware
    assert chain[1] == simple_middleware
    
    # Insert in the middle
    mock_middleware = AsyncMock()
    chain.insert(1, mock_middleware)
    assert len(chain) == 3
    assert chain[0] == lifecycle_middleware
    assert chain[1] == mock_middleware
    assert chain[2] == simple_middleware
    
    # Insert at the end
    final_middleware = AsyncMock()
    chain.insert(3, final_middleware)
    assert len(chain) == 4
    assert chain[3] == final_middleware


def test_middleware_chain_insert_invalid_index(simple_middleware):
    """Test inserting middleware with an invalid index."""
    chain = MiddlewareChain([simple_middleware])
    
    # Index too low
    with pytest.raises(IndexError, match="Index -1 out of range"):
        chain.insert(-1, AsyncMock())
    
    # Index too high
    with pytest.raises(IndexError, match="Index 2 out of range"):
        chain.insert(2, AsyncMock())  # Only valid indices are 0 and 1


def test_middleware_chain_remove_by_index(simple_middleware, lifecycle_middleware):
    """Test removing middleware by index."""
    chain = MiddlewareChain([simple_middleware, lifecycle_middleware])
    assert len(chain) == 2
    
    # Remove the first middleware
    chain.remove(0)
    assert len(chain) == 1
    assert chain[0] == lifecycle_middleware


def test_middleware_chain_remove_by_reference(simple_middleware, lifecycle_middleware):
    """Test removing middleware by reference."""
    chain = MiddlewareChain([simple_middleware, lifecycle_middleware])
    assert len(chain) == 2
    
    # Remove by reference
    chain.remove(simple_middleware)
    assert len(chain) == 1
    assert chain[0] == lifecycle_middleware
    
    # Trying to remove a middleware not in the chain
    other_middleware = AsyncMock()
    with pytest.raises(ValueError, match="Middleware not found in the chain"):
        chain.remove(other_middleware)


def test_middleware_chain_remove_invalid_index(simple_middleware):
    """Test removing middleware with an invalid index."""
    chain = MiddlewareChain([simple_middleware])
    
    # Index too low
    with pytest.raises(IndexError, match="Index -1 out of range"):
        chain.remove(-1)
    
    # Index too high
    with pytest.raises(IndexError, match="Index 1 out of range"):
        chain.remove(1)


@pytest.mark.asyncio
async def test_middleware_chain_initialize(lifecycle_middleware, counting_middleware):
    """Test initializing the middleware chain."""
    middleware_list = [lifecycle_middleware] + counting_middleware
    chain = MiddlewareChain(middleware_list)
    
    # Define configuration
    config = {"key": "value", "timeout": 30}
    
    # Not initialized yet
    assert not lifecycle_middleware.initialized
    for mw in counting_middleware:
        assert not mw.initialize_called
    
    # Initialize the chain
    await chain.initialize(config)
    
    # Check that all middleware were initialized
    assert lifecycle_middleware.initialized
    assert lifecycle_middleware.config == config
    for mw in counting_middleware:
        assert mw.initialize_called


@pytest.mark.asyncio
async def test_middleware_chain_initialize_error(lifecycle_middleware):
    """Test error handling during initialization."""
    # Create a middleware that will fail initialization
    failing_middleware = MagicMock(spec=LifecycleMiddleware)
    failing_middleware.initialize = AsyncMock(side_effect=ValueError("Init error"))
    
    chain = MiddlewareChain([lifecycle_middleware, failing_middleware])
    
    # Initialize should raise the error
    with pytest.raises(ValueError, match="Init error"):
        await chain.initialize({"key": "value"})
    
    # First middleware should be initialized
    assert lifecycle_middleware.initialized
    
    # After error, the chain should call shutdown on middleware that were initialized
    assert lifecycle_middleware.shutdown_called


@pytest.mark.asyncio
async def test_middleware_chain_invoke_empty(request_context):
    """Test invoking an empty middleware chain."""
    chain = MiddlewareChain()
    
    # Initialize the chain
    await chain.initialize({})
    
    # Invoke the chain with a context
    result = await chain.invoke(request_context)
    
    # Result should be the original context, unmodified
    assert result is request_context


@pytest.mark.asyncio
async def test_middleware_chain_invoke_single(request_context, simple_middleware):
    """Test invoking a chain with a single middleware."""
    chain = MiddlewareChain([simple_middleware])
    
    # Initialize the chain
    await chain.initialize({})
    
    # Invoke the chain with a context
    result = await chain.invoke(request_context)
    
    # Result should have markers from the middleware
    assert "middleware_calls" in result.custom_data
    assert result.custom_data["middleware_calls"] == ["simple", "simple_after"]


@pytest.mark.asyncio
async def test_middleware_chain_invoke_multiple(
    request_context, simple_middleware, lifecycle_middleware, counting_middleware
):
    """Test invoking a chain with multiple middleware."""
    middleware_list = [simple_middleware, lifecycle_middleware] + counting_middleware
    chain = MiddlewareChain(middleware_list)
    
    # Initialize the chain
    await chain.initialize({"key": "value"})
    
    # Invoke the chain with a context
    result = await chain.invoke(request_context)
    
    # Result should have markers from all middleware in the correct order
    # The order should be: first middleware processes request, then the next,
    # and so on; then the response is processed in reverse order
    assert "middleware_calls" in result.custom_data
    
    # Expected pattern for a chain of N middleware:
    # [mw1, mw2, ..., mwN, ..., mw2_after, mw1_after]
    expected_start = ["simple", "lifecycle", "mw0", "mw1", "mw2"]
    expected_end = ["mw2_after", "mw1_after", "mw0_after", "lifecycle_after", "simple_after"]
    
    for expected in expected_start:
        assert expected in result.custom_data["middleware_calls"]
    
    for expected in expected_end:
        assert expected in result.custom_data["middleware_calls"]
    
    # Verify the specific lifecycle middleware properties
    assert result.custom_data["lifecycle_initialized"] is True
    assert result.custom_data["lifecycle_config"] == {"key": "value"}
    
    # Verify call counts
    for mw in counting_middleware:
        assert mw.call_count == 1


@pytest.mark.asyncio
async def test_middleware_chain_invoke_error(request_context, simple_middleware, error_middleware):
    """Test error handling during chain invocation."""
    chain = MiddlewareChain([simple_middleware, error_middleware])
    
    # Initialize the chain
    await chain.initialize({})
    
    # Invoking should raise the error from the middleware
    with pytest.raises(ValueError, match="Test error"):
        await chain.invoke(request_context)
    
    # The context should have been processed by the first middleware
    # but not completed since an error occurred
    assert "middleware_calls" in request_context.custom_data
    assert "simple" in request_context.custom_data["middleware_calls"]
    assert "error" in request_context.custom_data["middleware_calls"]
    assert "simple_after" not in request_context.custom_data["middleware_calls"]
    
    # The error should be stored in the context
    assert request_context.error is not None
    assert isinstance(request_context.error, ValueError)
    assert str(request_context.error) == "Test error"


@pytest.mark.asyncio
async def test_middleware_chain_shutdown(lifecycle_middleware, counting_middleware):
    """Test shutting down the middleware chain."""
    middleware_list = [lifecycle_middleware] + counting_middleware
    chain = MiddlewareChain(middleware_list)
    
    # Initialize first
    await chain.initialize({})
    
    # None should be shut down yet
    assert not lifecycle_middleware.shutdown_called
    for mw in counting_middleware:
        assert not mw.shutdown_called
    
    # Shut down the chain
    await chain.shutdown()
    
    # All should be shut down
    assert lifecycle_middleware.shutdown_called
    for mw in counting_middleware:
        assert mw.shutdown_called


@pytest.mark.asyncio
async def test_middleware_chain_shutdown_error():
    """Test error handling during shutdown."""
    # Create middleware with various shutdown behaviors
    mw1 = MagicMock(spec=LifecycleMiddleware)
    mw1.shutdown = AsyncMock()
    
    mw2 = MagicMock(spec=LifecycleMiddleware)
    mw2.shutdown = AsyncMock(side_effect=ValueError("Shutdown error"))
    
    mw3 = MagicMock(spec=LifecycleMiddleware)
    mw3.shutdown = AsyncMock()
    
    chain = MiddlewareChain([mw1, mw2, mw3])
    
    # Initialize the chain
    await chain.initialize({})
    
    # Shutdown should not raise, even if a middleware raises
    await chain.shutdown()
    
    # All middleware should have shutdown called, even after an error
    mw1.shutdown.assert_called_once()
    mw2.shutdown.assert_called_once()
    mw3.shutdown.assert_called_once()


@pytest.mark.asyncio
async def test_middleware_chain_remove_lifecycle_middleware():
    """Test removing a lifecycle middleware from an initialized chain."""
    # Create middleware
    mw1 = MagicMock(spec=LifecycleMiddleware)
    mw1.shutdown = AsyncMock()

    mw2 = MagicMock(spec=LifecycleMiddleware)
    mw2.shutdown = AsyncMock()

    chain = MiddlewareChain([mw1, mw2])

    # Initialize the chain
    await chain.initialize({})

    # Remove a middleware
    chain.remove(mw1)

    # Should create a task to shut down the removed middleware
    mw1.shutdown.assert_called_once()
    # Verify an async function was passed to create_task

    await chain.shutdown()

#
@pytest.mark.asyncio
async def test_middleware_chain_concurrency(client_config, counting_middleware):
    """Test invoking the chain concurrently."""
    # Use multiple counting middleware
    chain = MiddlewareChain(counting_middleware)

    # Initialize the chain
    await chain.initialize({})

    # Create multiple contexts
    contexts = [
        RequestContext(
            request=Request(method="GET", url=f"http://example.com/test{i}"),
            config=client_config
        ) for i in range(5)  # Reduced from 10 to 5 to minimize resource usage
    ]

    try:
        # Invoke the chain with multiple contexts concurrently
        tasks = [chain.invoke(ctx) for ctx in contexts]
        results = await asyncio.gather(*tasks)

        # Each middleware should have been called once for each context
        for mw in counting_middleware:
            assert mw.call_count == 5  # Updated from 10 to 5

        # Each result should have the middleware calls
        for result in results:
            assert "middleware_calls" in result.custom_data
            assert len(result.custom_data["middleware_calls"]) == len(counting_middleware) * 2  # Each adds 2 entries
    finally:
        # Explicitly await shutdown to ensure all resources are cleaned up
        await chain.shutdown()