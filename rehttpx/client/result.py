from typing import TypeVar, Generic, Optional

from pydantic import BaseModel, Field, field_validator

from .request import Request
from .response import Response
from ..models import RequestMetrics

T = TypeVar("T", bound=(BaseModel | None))


class Result(BaseModel, Generic[T]):
    """Standard return type encapsulating the outcome of a client request.

    This class serves as the unified return type for all client methods,
    providing access to the original request, response data, any errors
    that occurred, and performance metrics.

    The class is generic and can be parametrized with a specific Pydantic model
    that represents the expected response data structure.

    Attributes:
        request: The original request that was sent
        response: The HTTP response received (if successful)
        data: Parsed response data as a Pydantic model (if successful and model provided)
        error: Exception that occurred during processing (if failed)
        metrics: Performance metrics collected during the request

    Examples:
        Creating a Result with successful response:
        ```python
        from pydantic import BaseModel

        class User(BaseModel):
            id: int
            name: str
            email: str

        result = Result[User](
            request=request,
            response=response,
            data=User(id=1, name="John Doe", email="john@example.com"),
            metrics=metrics
        )
        ```

        Creating a Result with an error:
        ```python
        result = Result[User](
            request=request,
            error=HTTPError("Connection refused"),
            metrics=metrics
        )
        ```

        Using the Result in client code:
        ```python
        result = await client.get("https://api.example.com/users/1", model=User)

        if result.error:
            print(f"Error: {result.error}")
        else:
            user = result.data  # Typed as User
            print(f"User: {user.name}, Email: {user.email}")
            print(f"Request took {result.metrics.total_duration_ms:.2f}ms")
        ```
    """

    request: Request = Field(..., description="The original request that was sent")
    response: Optional[Response] = Field(
        default=None, description="The HTTP response received (if successful)"
    )
    data: Optional[T] = Field(
        default=None,
        description="Parsed response data as a Pydantic model (if successful and model provided)",
    )
    error: Optional[BaseException] = Field(
        default=None,
        description="Exception that occurred during processing (if failed)",
    )
    metrics: Optional[RequestMetrics] = Field(
        default=None, description="Performance metrics collected during the request"
    )

    model_config = {"arbitrary_types_allowed": True}

    @field_validator("data")
    @classmethod
    def validate_data_with_error(cls, value: Optional[T], info):
        """Validate that data and error are not both present.

        Args:
            value: The data value to validate
            info: Validation context

        Returns:
            The validated data value

        Raises:
            ValueError: If both data and error are present
        """
        error = info.data.get("error")
        if value is not None and error is not None:
            raise ValueError("Cannot have both data and error in a Result")
        return value

    @property
    def is_success(self) -> bool:
        """Check if the request was successful.

        A request is considered successful if there is no error and either:
        1. There is a response with a successful status code, or
        2. There is parsed data available

        Returns:
            True if the request was successful, False otherwise
        """
        return self.error is None and (
            (self.response is not None and self.response.is_success)
            or self.data is not None
        )

    @property
    def is_error(self) -> bool:
        """Check if the request resulted in an error.

        Returns:
            True if there is an error, False otherwise
        """
        return self.error is not None

    @property
    def status_code(self) -> Optional[int]:
        """Get the HTTP status code if a response was received.

        Returns:
            The status code or None if no response was received
        """
        return self.response.status_code if self.response else None

    @property
    def elapsed_ms(self) -> Optional[float]:
        """Get the total request duration in milliseconds.

        Returns:
            Total duration in milliseconds or None if not yet completed
        """
        return self.metrics.total_duration_ms if self.metrics else None

    @property
    def redirect_count(self) -> int:
        """Get the number of redirects that occurred during the request.

        Returns:
            Number of redirects
        """
        return self.metrics.redirect_count if self.metrics else 0

    @property
    def retry_count(self) -> int:
        """Get the number of retry attempts made during the request.

        Returns:
            Number of retry attempts
        """
        return self.metrics.retry_attempts if self.metrics else 0
