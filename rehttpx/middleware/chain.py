"""Middleware chain execution and management.

This module provides the :class:`MiddlewareChain` class, which manages the
execution of middleware components in a configurable sequence. The chain
handles both callable and lifecycle middleware, ensuring proper initialization
and cleanup of resources.

Execution Model
---------------
Middleware executes in a nested call pattern where each middleware:

1. Receives the request context and a ``call_next`` function
2. Can modify the context before calling ``call_next``
3. Calls ``call_next`` to continue the chain
4. Can modify the context after ``call_next`` returns
5. Returns the final context

This pattern enables middleware to wrap the entire request lifecycle,
implementing cross-cutting concerns like logging, timing, authentication,
caching, and error handling.

Example execution flow::

    Request → Middleware A → Middleware B → HTTP Client → Response
              ↓ pre-process   ↓ pre-process   ↓ actual request
              ↑ post-process  ↑ post-process  ↑ actual response
"""

from typing import Optional, List, Union, cast, Callable, Awaitable
from rehttpx.logging import get_logger
from .interface import Middleware, LifecycleMiddleware
from .context import RequestContext

logger = get_logger(__name__)


class MiddlewareChain:
    """Manages and executes middleware components in a configurable sequence.

    The MiddlewareChain orchestrates the execution of middleware components,
    handling both simple callable middleware and lifecycle-aware middleware
    with proper initialization and cleanup.

    Features:
    * Dynamic middleware composition with ``use()``, ``insert()``, ``remove()``
    * Automatic lifecycle management for stateful middleware
    * Execution order control and chain manipulation
    * Comprehensive logging and error handling

    Usage:
        Basic chain setup::

            >>> chain = MiddlewareChain()
            >>> await chain.use(logging_middleware)
            >>> await chain.use(auth_middleware)
            >>>
            >>> # Use with ReClient
            >>> async with ReClient(middleware=chain) as client:
            ...     response = await client.get("https://api.example.com")
            >>>
        Advanced chain manipulation::

            >>> # Insert middleware at specific position
            >>> await chain.insert(0, timing_middleware)  # First in chain
            >>>
            >>> # Remove middleware
            >>> await chain.remove(auth_middleware)
            >>>
            >>> # Clear and rebuild
            >>> await chain.clear()
            >>> await chain.use(new_middleware)
            >>>
        Lifecycle middleware::

            >>> class DatabaseMiddleware:
            ...     async def initialize(self, config=None):
            ...         self.db = await connect_database()
            ...
            ...     async def __call__(self, context, call_next):
            ...         context.custom_data["db"] = self.db
            ...         return await call_next(context)
            ...
            ...     async def shutdown(self):
            ...         await self.db.close()
            >>>
            >>> await chain.use(DatabaseMiddleware())  # Auto-initialized
    """

    def __init__(self, middleware: Optional[List[Middleware]] = None):
        """Initialize the middleware chain.

        Args:
            middleware: Optional list of middleware components to initialize the chain
        """
        self._middleware: List[Middleware] = middleware or []
        self._initialized = False

    @property
    def middleware(self) -> List[Middleware]:
        """Get the list of middleware components in the chain.

        Returns:
            The list of middleware components
        """
        return self._middleware

    async def use(self, middleware: Middleware) -> "MiddlewareChain":
        """Add middleware to the end of the chain.

        Args:
            middleware: The middleware component to add

        Returns:
            The middleware chain for method chaining
        """
        if self._initialized:
            logger.warning("Adding middleware to an already initialized chain. ")

        if isinstance(middleware, LifecycleMiddleware):
            await middleware.initialize()

        self._middleware.append(middleware)
        logger.debug(
            "Middleware added",
            extra={
                "event": "middleware_added",
                "middleware": middleware.__class__.__name__,
                "position": len(self._middleware) - 1,
            },
        )
        return self

    async def append(self, middleware: Middleware) -> "MiddlewareChain":
        """Add middleware to the end of the chain (alias for use).

        Args:
            middleware: The middleware component to add

        Returns:
            The middleware chain for method chaining
        """
        return await self.use(middleware)

    async def insert(self, index: int, middleware: Middleware) -> "MiddlewareChain":
        """Insert middleware at a specific position in the chain.

        Args:
            index: The position where the middleware should be inserted
            middleware: The middleware component to insert

        Returns:
            The middleware chain for method chaining

        Raises:
            IndexError: If the index is out of range
        """
        if index < 0 or index > len(self._middleware):
            raise IndexError(
                f"Index {index} out of range for middleware chain of length {len(self._middleware)}"
            )

        if self._initialized:
            logger.warning("Inserting middleware to an already initialized chain. ")

        if isinstance(middleware, LifecycleMiddleware):
            await middleware.initialize()

        self._middleware.insert(index, middleware)
        logger.debug(
            "Middleware inserted",
            extra={
                "event": "middleware_inserted",
                "middleware": middleware.__class__.__name__,
                "position": index,
            },
        )
        return self

    async def remove(self, middleware: Union[Middleware, int]) -> "MiddlewareChain":
        """Remove middleware from the chain.

        Args:
            middleware: The middleware component to remove, or its index in the chain

        Returns:
            The middleware chain for method chaining

        Raises:
            ValueError: If the middleware is not found in the chain
            IndexError: If the index is out of range
        """
        if isinstance(middleware, int):
            if middleware < 0 or middleware >= len(self._middleware):
                raise IndexError(
                    f"Index {middleware} out of range for middleware chain of length {len(self._middleware)}"
                )

            # If initialized, shutdown the middleware being removed
            middleware = self._middleware.pop(middleware)
            if self._initialized and isinstance(middleware, LifecycleMiddleware):
                await middleware.shutdown()
        else:
            try:
                self._middleware.remove(middleware)
                # If initialized, shutdown the middleware being removed
                if self._initialized and isinstance(middleware, LifecycleMiddleware):
                    await middleware.shutdown()
            except ValueError:
                raise ValueError("Middleware not found in the chain")

        logger.debug(
            "Middleware removed",
            extra={
                "event": "middleware_removed",
                "middleware": getattr(
                    middleware, "__class__", type(middleware)
                ).__name__,
                "chain_length": len(self._middleware),
            },
        )

        return self

    async def initialize(self) -> None:
        """Initialize all middleware components in the chain.

        This method calls the initialize method on all middleware components
        that implement the LifecycleMiddleware protocol. It initializes them
        in the order they appear in the chain, as the order may be important
        for proper setup of dependencies between middleware components.

        """

        # Initialize middleware in order (first to last)
        for i, middleware in enumerate(self._middleware):
            if isinstance(middleware, LifecycleMiddleware):
                try:
                    await middleware.initialize()
                except Exception as e:
                    logger.error(f"Error initializing middleware {i}: {e}", exc_info=e)
                    # If initialization fails, cleanly shut down any middleware that was already initialized
                    if i > 0:
                        logger.info(
                            f"Shutting down {i} previously initialized middleware components due to error"
                        )
                        for j in range(i - 1, -1, -1):
                            if isinstance(self._middleware[j], LifecycleMiddleware):
                                try:
                                    await cast(
                                        LifecycleMiddleware, self._middleware[j]
                                    ).shutdown()
                                except Exception as shutdown_error:
                                    logger.error(
                                        f"Error shutting down middleware {j} during initialization failure: {shutdown_error}"
                                    )
                    raise

        self._initialized = True
        logger.info(
            f"Middleware chain initialized with {len(self._middleware)} components"
        )

    async def invoke(
        self,
        context: RequestContext,
        next: Callable[["RequestContext"], Awaitable["RequestContext"]],
    ) -> RequestContext:
        """Process a request context through the middleware chain.

        This method invokes each middleware component in the chain in sequence,
        passing the context from one middleware to the next. Each middleware can
        modify the context and decide whether to continue the chain.

        Args:
            context: The request context to process

        Returns:
            The processed request context
        """
        if not self._initialized:
            logger.warning("Middleware chain is being invoked before initialization")

        if not self._middleware:
            logger.debug("Empty middleware chain, returning context unmodified")
            return await next(context)

        # Create a function to process the middleware chain
        async def process_chain(index: int, ctx: "RequestContext") -> "RequestContext":
            if index >= len(self._middleware):
                # End of chain reached, return the context
                return await next(ctx)

            # Get the current middleware
            current = self._middleware[index]

            # Create a function to call the next middleware
            async def call_next(next_ctx: "RequestContext") -> "RequestContext":
                return await process_chain(index + 1, next_ctx)

            # Call the current middleware with the context and next function
            try:
                logger.debug(
                    f"Invoking middleware {index}: {current.__class__.__name__}"
                )
                processed_ctx = await current(ctx, call_next)
                return processed_ctx
            except Exception as e:
                logger.error(f"Error in middleware {index}: {e}", exc_info=e)
                ctx.error = e
                raise

        # Start processing the chain from the first middleware
        return await process_chain(0, context)

    async def shutdown(self) -> None:
        """Shut down all middleware components in the chain.

        This method calls the shutdown method on all middleware components
        that implement the LifecycleMiddleware protocol. It shuts them down in
        reverse order (last to first) to ensure proper cleanup of dependencies
        between middleware components.
        """
        if not self._initialized:
            logger.warning("Middleware chain shutdown called before initialization")
            return

        # Shut down middleware in reverse order (last to first)
        # This is important as middleware early in the chain might depend on
        # middleware later in the chain, so we need to shut down in reverse order
        for i in range(len(self._middleware) - 1, -1, -1):
            middleware = self._middleware[i]
            if isinstance(middleware, LifecycleMiddleware):
                try:
                    await middleware.shutdown()
                except Exception as e:
                    logger.error(f"Error shutting down middleware {i}: {e}", exc_info=e)
                    # Continue shutting down other middleware even if one fails

        self._initialized = False
        logger.info("Middleware chain shutdown complete")

    def __len__(self) -> int:
        """Get the number of middleware components in the chain.

        Returns:
            The number of middleware components
        """
        return len(self._middleware)

    def __getitem__(self, index: int) -> Middleware:
        """Get middleware at a specific position in the chain.

        Args:
            index: The position of the middleware to get

        Returns:
            The middleware component at the specified position

        Raises:
            IndexError: If the index is out of range
        """
        return self._middleware[index]
