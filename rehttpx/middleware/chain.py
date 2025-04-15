"""
Middleware chain for managing middleware components.

This module provides the MiddlewareChain class for managing the sequence of
middleware components that process HTTP requests and responses. It supports
adding, removing, and invoking middleware in a specific order, and handles
initialization and shutdown of middleware components.

The middleware chain is a key part of the request processing pipeline, allowing
for modular, composable behavior where each middleware can modify the request
context before and after the actual HTTP request is made.
"""

import asyncio
import logging
import time
from typing import Any, Dict, List, Optional, Union, cast

from .interface import Middleware, LifecycleMiddleware
from .context import RequestContext

logger = logging.getLogger("rehttpx")


class MiddlewareChain:
    """Chain of middleware components for request processing.

    The MiddlewareChain manages the ordered sequence of middleware components
    that process HTTP requests and responses. It supports adding, removing, and
    invoking middleware in a specific order, with proper initialization and
    cleanup of resources.

    Middleware can be added to the chain in various ways:
    - At initialization with a list of middleware
    - Using the `use` method to add middleware to the end of the chain
    - Using the `append` method as an alias for `use`
    - Using the `insert` method to add middleware at a specific position

    The chain can process requests through all middleware components in sequence,
    with each middleware having the ability to modify the request context or
    short-circuit the chain.
    """

    def __init__(self, middleware: Optional[List[Middleware]] = None):
        """Initialize the middleware chain.

        Args:
            middleware: Optional list of middleware components to initialize the chain
        """
        self._middleware: List[Middleware] = middleware or []
        self._initialized = False
        self._config: Dict[str, Any] = {}
        self._background_tasks: List[asyncio.Task] = []

    @property
    def middleware(self) -> List[Middleware]:
        """Get the list of middleware components in the chain.

        Returns:
            The list of middleware components
        """
        return self._middleware

    def use(self, middleware: Middleware) -> "MiddlewareChain":
        """Add middleware to the end of the chain.

        Args:
            middleware: The middleware component to add

        Returns:
            The middleware chain for method chaining
        """
        if self._initialized:
            logger.warning(
                "Adding middleware to an already initialized chain. "
                "The new middleware will need to be explicitly initialized."
            )

        self._middleware.append(middleware)
        return self

    def append(self, middleware: Middleware) -> "MiddlewareChain":
        """Add middleware to the end of the chain (alias for use).

        Args:
            middleware: The middleware component to add

        Returns:
            The middleware chain for method chaining
        """
        return self.use(middleware)

    def insert(self, index: int, middleware: Middleware) -> "MiddlewareChain":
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
            logger.warning(
                "Inserting middleware to an already initialized chain. "
                "The new middleware will need to be explicitly initialized."
            )

        self._middleware.insert(index, middleware)
        return self

    def remove(self, middleware: Union[Middleware, int]) -> "MiddlewareChain":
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
            if self._initialized and isinstance(
                self._middleware[middleware], LifecycleMiddleware
            ):
                # We don't create a task here as shutdown should be executed synchronously
                # to ensure proper cleanup before continuing
                task = asyncio.create_task(
                    cast(LifecycleMiddleware, self._middleware[middleware]).shutdown()
                )
                self._background_tasks.append(task)

            self._middleware.pop(middleware)
        else:
            try:
                # If initialized, shutdown the middleware being removed
                if self._initialized and isinstance(middleware, LifecycleMiddleware):
                    # We don't create a task here as shutdown should be executed synchronously
                    # to ensure proper cleanup before continuing
                    task = asyncio.create_task(middleware.shutdown())
                    self._background_tasks.append(task)

                self._middleware.remove(middleware)
            except ValueError:
                raise ValueError("Middleware not found in the chain")

        return self

    async def initialize(self, config: Dict[str, Any]) -> None:
        """Initialize all middleware components in the chain.

        This method calls the initialize method on all middleware components
        that implement the LifecycleMiddleware protocol. It initializes them
        in the order they appear in the chain, as the order may be important
        for proper setup of dependencies between middleware components.

        Args:
            config: Configuration to pass to each middleware component
        """
        self._config = config

        # Initialize middleware in order (first to last)
        for i, middleware in enumerate(self._middleware):
            if isinstance(middleware, LifecycleMiddleware):
                try:
                    logger.debug(
                        f"Initializing middleware {i}: {middleware.__class__.__name__}"
                    )
                    start_time = time.monotonic()
                    await middleware.initialize(config)
                    elapsed_ms = (time.monotonic() - start_time) * 1000
                    logger.debug(f"Middleware {i} initialized in {elapsed_ms:.2f}ms")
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

    async def invoke(self, context: RequestContext) -> RequestContext:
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
            return context

        # Create a function to process the middleware chain
        async def process_chain(index: int, ctx: RequestContext) -> RequestContext:
            if index >= len(self._middleware):
                # End of chain reached, return the context
                return ctx

            # Get the current middleware
            current = self._middleware[index]

            # Create a function to call the next middleware
            async def call_next(next_ctx: RequestContext) -> RequestContext:
                return await process_chain(index + 1, next_ctx)

            # Call the current middleware with the context and next function
            try:
                logger.debug(
                    f"Invoking middleware {index}: {current.__class__.__name__}"
                )
                start_time = time.monotonic()
                processed_ctx = await current(ctx, call_next)
                elapsed_ms = (time.monotonic() - start_time) * 1000
                logger.debug(f"Middleware {index} completed in {elapsed_ms:.2f}ms")
                return processed_ctx
            except Exception as e:
                logger.error(f"Error in middleware {index}: {e}", exc_info=e)
                # Store the error in the context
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

        # Wait for background tasks to complete
        if self._background_tasks:
            logger.info(
                f"Waiting for {len(self._background_tasks)} background tasks to complete"
            )
            await asyncio.gather(*self._background_tasks)
            self._background_tasks.clear()
            logger.info("All background tasks completed")

        # Shut down middleware in reverse order (last to first)
        # This is important as middleware early in the chain might depend on
        # middleware later in the chain, so we need to shut down in reverse order
        for i in range(len(self._middleware) - 1, -1, -1):
            middleware = self._middleware[i]
            if isinstance(middleware, LifecycleMiddleware):
                try:
                    logger.debug(
                        f"Shutting down middleware {i}: {middleware.__class__.__name__}"
                    )
                    start_time = time.monotonic()
                    await middleware.shutdown()
                    elapsed_ms = (time.monotonic() - start_time) * 1000
                    logger.debug(f"Middleware {i} shutdown in {elapsed_ms:.2f}ms")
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
