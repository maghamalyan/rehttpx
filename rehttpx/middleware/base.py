"""
Base middleware interface definition.

This module defines the base Middleware abstract class that all middleware
components must implement. The Middleware class provides the contract for
processing requests, responses, and exceptions during the HTTP request
lifecycle.

The middleware interface is designed to be simple and flexible, allowing
for a wide range of middleware implementations. Each middleware component
can modify the request context before a request is sent, process the response
after it is received, and handle exceptions that occur during processing.
"""

from abc import ABC

from ..models import RequestContext


class Middleware(ABC):
    """Base class for all middleware components."""

    async def process_request(self, context: RequestContext) -> RequestContext:
        """Process the request before it is sent."""
        return context

    async def process_response(self, context: RequestContext) -> RequestContext:
        """Process the response after it is received."""
        return context

    async def process_exception(self, context: RequestContext) -> RequestContext:
        """Process an exception raised during request execution.

        The exception should be available in context.error.
        """
        return context
