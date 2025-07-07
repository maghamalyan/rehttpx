"""
Middleware protocol definitions for flexible request processing.

This module defines the core protocols that middleware components must implement,
providing both simple callable interfaces and full lifecycle management.

Protocol Types
--------------
* :class:`CallableMiddleware` - Simple function-based middleware
* :class:`LifecycleMiddleware` - Stateful middleware with init/cleanup
* :class:`Middleware` - Union type accepting either protocol

The callable approach is ideal for stateless operations like logging or timing,
while lifecycle middleware supports complex scenarios requiring resource management
like database connections or external service integrations.

Design Philosophy
-----------------
These protocols enable both functional and object-oriented middleware patterns:

* **Functional**: Simple async functions for lightweight operations
* **Object-oriented**: Classes with state and lifecycle for complex scenarios
* **Composable**: Mix and match different middleware types in chains
* **Type-safe**: Full typing support with runtime checking
"""

from typing import Awaitable, Callable, Protocol, runtime_checkable

from .context import RequestContext


@runtime_checkable
class CallableMiddleware(Protocol):
    """Protocol for basic callable middleware components.

    This protocol defines the minimum interface for callable middleware functions.
    Each middleware receives the request context and a next function, and must
    call the next function to continue the middleware chain.

    Callable middleware allows for more functional style implementations
    without requiring class definitions, especially useful for simple
    middleware that doesn't need to maintain state or perform initialization/cleanup.

    Example:
        ```python
        async def logging_middleware(
            context: RequestContext,
            call_next: Callable[[RequestContext], Awaitable[RequestContext]]
        ) -> RequestContext:
            print(f"Processing request: {context.request.url}")
            try:
                result = await call_next(context)
                print(f"Request completed in {result.elapsed_ms}ms")
                return result
            except Exception as e:
                print(f"Request failed: {e}")
                raise
        ```
    """

    async def __call__(
        self,
        context: RequestContext,
        call_next: Callable[[RequestContext], Awaitable[RequestContext]],
    ) -> RequestContext:
        """Process the request through this middleware.

        Args:
            context: The current request context
            call_next: Function to call the next middleware in the chain

        Returns:
            The processed request context
        """
        ...


@runtime_checkable
class LifecycleMiddleware(CallableMiddleware, Protocol):
    """Protocol for middleware with initialization and cleanup lifecycle methods.

    This protocol extends the basic CallableMiddleware protocol with methods for initialization
    and cleanup. Middleware implementing this protocol can perform setup operations
    when created and clean up resources when no longer needed. This is particularly
    useful for middleware that needs to establish connections to external services
    like databases, caches, or message queues.

    Example:
        ```python
        class DatabaseMiddleware:
            def __init__(self, connection_string: str):
                self.connection_string = connection_string
                self.db_connection = None

            async def initialize(self, config: Dict[str, Any]) -> None:
                self.db_connection = await create_connection(self.connection_string)

            async def __call__(
                self,
                context: RequestContext,
                call_next: Callable[[RequestContext], Awaitable[RequestContext]]
            ) -> RequestContext:
                # Attach db connection to context
                context.custom_data["db"] = self.db_connection
                return await call_next(context)

            async def shutdown(self) -> None:
                if self.db_connection:
                    await self.db_connection.close()
                    self.db_connection = None
        ```
    """

    async def initialize(self) -> None:
        """Initialize the middleware with configuration settings.

        This method is called once when the middleware is added to the pipeline,
        before any requests are processed. Use it to set up resources like
        database connections, cache clients, or other external services.

        Args:
            config: Dictionary containing configuration settings
        """
        ...

    async def shutdown(self) -> None:
        """Clean up resources used by the middleware.

        This method is called when the middleware is being removed or when the
        application is shutting down. Use it to close connections, flush buffers,
        or perform any other necessary cleanup operations.
        """
        ...


Middleware = CallableMiddleware | LifecycleMiddleware
"""Union type representing either a CallableMiddleware or LifecycleMiddleware.

This type allows functions to accept any middleware implementation, whether
it's a simple callable middleware or a full lifecycle middleware with
initialization and cleanup methods. When using this type, code should check
for the presence of initialize/shutdown methods if they need to use them:

Example:
    ```python
    async def add_middleware(app, middleware: Middleware) -> None:
        # Check if the middleware has lifecycle methods
        if isinstance(middleware, LifecycleMiddleware):
            # Initialize the middleware with configuration
            await middleware.initialize(app.config)

            # Register shutdown hook for cleanup
            app.on_shutdown(middleware.shutdown)

        # Add the middleware to the pipeline
        app.middleware_stack.append(middleware)
    ```
"""
