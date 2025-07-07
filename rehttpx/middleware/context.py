"""Request context for middleware state management.

This module provides the :class:`RequestContext` class, which serves as the
primary state container that flows through the middleware pipeline. It carries
all request-related information, timing data, custom middleware state, and
the eventual response or error.

The context enables middleware components to:
* Share data with other middleware in the chain
* Track request timing and metrics
* Access the original request and final response
* Handle errors consistently across the pipeline

Design Principles
-----------------
* **Immutable request**: The original request is preserved unchanged
* **Mutable state**: Custom data and metrics can be modified by middleware
* **Single source of truth**: All request state flows through one object
* **Type safety**: Full typing support for all context fields
"""

import time
from dataclasses import dataclass, field
from typing import Any, Dict, Optional, TYPE_CHECKING


if TYPE_CHECKING:
    from rehttpx.request import Request
    from rehttpx.response import Response
    from rehttpx.client.client import ReClient


@dataclass
class RequestContext:
    """Per-request state container passed through middleware chain.

    This class serves as the primary container for request state that flows through
    the middleware pipeline. It holds the original request, configuration,
    accumulated metrics, and any errors or responses generated during processing.

    Attributes:
        request: The original HTTP request being processed
        start_time: Timestamp when processing started (monotonic time)
        custom_data: Dictionary for middleware components to share data
        metrics: Collection of metrics for this request
        response: HTTP response object (populated after successful processing)
        error: Exception object (populated if an error occurs during processing)
        metrics_collector: Optional metrics collector for recording metrics

    Examples:
        Creating a request context:
        ```python
        context = RequestContext(
            request=Request(method="GET", url="https://api.example.com/users"),
            config=client_config
        )
        ```

        Using context in middleware:
        ```python
        async def process_request(context):
            # Store data for other middleware
            context.custom_data["auth_user_id"] = "user123"

            # Track timing
            start = time.monotonic()
            # ... process ...
            elapsed = (time.monotonic() - start) * 1000
            context.metrics.middleware_timings_ms["auth_middleware"] = elapsed

            return context
        ```

        Handling response or error:
        ```python
        if context.error:
            handle_error(context.error)
        elif context.response:
            process_response(context.response)
        ```
    """

    client: "ReClient"

    request: "Request" = field(
        metadata={"description": "Original HTTP request being processed"}
    )
    start_time: float = field(
        default_factory=time.monotonic,
        metadata={"description": "Timestamp when processing started (monotonic time)"},
    )
    custom_data: Dict[str, Any] = field(
        default_factory=dict,
        metadata={"description": "Dictionary for middleware components to share data"},
    )
    # Fields populated during the request lifecycle
    response: Optional["Response"] = field(
        default=None,
        metadata={
            "description": "HTTP response object (populated after successful processing)",
        },
    )
    error: Optional[Exception] = field(
        default=None,
        metadata={
            "description": "Exception object (populated if an error occurs during processing)",
        },
    )

    @property
    def has_error(self) -> bool:
        """Check if the context has an error.

        Returns:
            True if an error is present, False otherwise
        """
        return self.error is not None

    @property
    def has_response(self) -> bool:
        """Check if the context has a response.

        Returns:
            True if a response is present, False otherwise
        """
        return self.response is not None

    @property
    def elapsed_ms(self) -> float:
        """Calculate the elapsed time in milliseconds since the start time.

        Returns:
            Elapsed time in milliseconds
        """
        return (time.monotonic() - self.start_time) * 1000
