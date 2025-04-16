import time
import uuid
from typing import Any, Dict, Optional, TYPE_CHECKING

from pydantic import BaseModel, Field, field_validator

from ..client.request import Request
from ..client.response import Response
from ..models import RequestMetrics
from ..metrics import MetricsCollector

if TYPE_CHECKING:
    from ..client.client import Client


class RequestContext(BaseModel):
    """Per-request state container passed through middleware chain.

    This class serves as the primary container for request state that flows through
    the middleware pipeline. It holds the original request, configuration,
    accumulated metrics, and any errors or responses generated during processing.

    Attributes:
        request_id: Unique identifier for this request
        request: The original HTTP request being processed
        config: Client configuration for this request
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

    client: Optional["Client"] = None  # todo:
    client_id: str = Field(
        default_factory=lambda: str(uuid.uuid4()),
        description="Unique identifier for this request",
    )  # todo:
    request_id: str = Field(
        default_factory=lambda: str(uuid.uuid4()),
        description="Unique identifier for this request",
    )
    request: Request = Field(
        ..., description="The original HTTP request being processed"
    )
    config: Any = Field(
        ..., description="Client configuration for this request"
    )  # Any to avoid circular import with ClientConfig
    start_time: float = Field(
        default_factory=time.monotonic,
        description="Timestamp when processing started (monotonic time)",
    )
    custom_data: Dict[str, Any] = Field(
        default_factory=dict,
        description="Dictionary for middleware components to share data",
    )
    metrics: RequestMetrics = Field(
        default_factory=RequestMetrics,
        description="Collection of metrics for this request",
    )
    # Fields populated during the request lifecycle
    response: Optional[Response] = Field(
        default=None,
        description="HTTP response object (populated after successful processing)",
    )
    error: Optional[Exception] = Field(
        default=None,
        description="Exception object (populated if an error occurs during processing)",
    )  # only set and handle at very end in the client
    metrics_collector: Optional[MetricsCollector] = Field(
        default=None, description="Optional metrics collector for recording metrics"
    )

    model_config = {"arbitrary_types_allowed": True}

    @field_validator("request_id")
    @classmethod
    def validate_request_id(cls, value: str) -> str:
        """Validate the request ID."""
        if not value:
            # Generate a new UUID if the request ID is empty
            return str(uuid.uuid4())
        return value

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

    def update_metrics(self) -> None:
        """Update metrics with the current elapsed time.

        This method is typically called at the end of request processing
        to update the total_duration_ms in the metrics object.
        """
        if self.metrics:
            self.metrics.total_duration_ms = self.elapsed_ms
