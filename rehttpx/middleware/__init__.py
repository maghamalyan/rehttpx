"""
Rehttpx middleware system for request/response processing.

This package provides a flexible middleware architecture that allows you to
intercept, modify, and enhance HTTP requests and responses. Middleware components
execute in a configurable chain, enabling powerful request processing patterns.

Key Features
------------
* **Flexible interfaces** - Both callable and class-based middleware
* **Lifecycle management** - Initialize and cleanup resources
* **Request context** - Shared state across middleware components
* **Chain composition** - Configurable execution order
* **Built-in middleware** - Caching, retries, rate limiting, circuit breaking

Quick Start
-----------
Create simple callable middleware::

    >>> async def timing_middleware(context, call_next):
    ...     start = time.time()
    ...     result = await call_next(context)
    ...     elapsed = time.time() - start
    ...     print(f"Request took {elapsed:.2f}s")
    ...     return result

Use with ReClient::

    >>> from rehttpx import ReClient
    >>> from rehttpx.middleware import MiddlewareChain
    >>>
    >>> chain = MiddlewareChain()
    >>> await chain.use(timing_middleware)
    >>>
    >>> async with ReClient(middleware=chain) as client:
    ...     response = await client.get("https://api.example.com")

Class-based middleware with lifecycle::

    >>> class DatabaseMiddleware:
    ...     async def initialize(self, config=None):
    ...         self.db = await connect_to_database()
    ...
    ...     async def __call__(self, context, call_next):
    ...         context.custom_data["db"] = self.db
    ...         return await call_next(context)
    ...
    ...     async def shutdown(self):
    ...         await self.db.close()

Architecture
------------
The middleware system consists of:
* :class:`RequestContext` - Per-request state container
* :class:`CallableMiddleware` - Protocol for simple function middleware
* :class:`LifecycleMiddleware` - Protocol for stateful middleware with lifecycle
* :class:`MiddlewareChain` - Manages and executes middleware in sequence
"""

from .interface import CallableMiddleware, LifecycleMiddleware, Middleware
from .chain import MiddlewareChain
from .context import RequestContext


__all__ = [
    "RequestContext",
    "CallableMiddleware",
    "LifecycleMiddleware",
    "Middleware",
    "MiddlewareChain",
]
