from typing import Dict, Optional, Any, Union

from pydantic import BaseModel, Field, HttpUrl, field_validator


class Request(BaseModel):
    """Internal representation of an outgoing HTTP request.

    This class represents the core request model used throughout the rehttpx library.
    It captures all the essential properties of an HTTP request including method, URL,
    headers, parameters, and content body.

    Attributes:
        method: HTTP method (GET, POST, PUT, etc.)
        url: Target URL as a Pydantic HttpUrl object for validation
        headers: HTTP headers as key-value pairs
        params: Query parameters as key-value pairs
        content: Request body content as string or bytes
        config: Runtime configuration options specific to this request

    Examples:
        Creating a basic GET request:
        ```python
        request = Request(
            method="GET",
            url="https://api.example.com/users"
        )
        ```

        Creating a POST request with JSON body:
        ```python
        request = Request(
            method="POST",
            url="https://api.example.com/users",
            headers={"Content-Type": "application/json"},
            content='{"name": "John Doe", "email": "john@example.com"}'
        )
        ```

        Creating a request with query parameters:
        ```python
        request = Request(
            method="GET",
            url="https://api.example.com/search",
            params={"q": "python", "limit": 10}
        )
        ```
    """

    method: str = Field(
        ...,
        description="HTTP method (GET, POST, PUT, etc.)",
        examples=["GET", "POST", "PUT", "DELETE", "PATCH", "HEAD", "OPTIONS"],
    )
    url: HttpUrl = Field(
        ..., description="Target URL as a Pydantic HttpUrl object for validation"
    )
    headers: Dict[str, str] = Field(
        default_factory=dict, description="HTTP headers as key-value pairs"
    )
    params: Optional[Dict[str, Any]] = Field(
        default=None, description="Query parameters to include in the request"
    )
    content: Optional[Union[str, bytes]] = Field(
        default=None, description="Request body content as string or bytes"
    )
    config: Dict[str, Any] = Field(
        default_factory=dict,
        description="Runtime configuration options specific to this request",
    )

    @property
    def url_str(self) -> str:
        """Get the URL as a string instead of HttpUrl object.

        Returns:
            String representation of the request URL
        """
        return str(self.url)

    @property
    def content_length(self) -> Optional[int]:
        """Get the content length in bytes.

        Returns:
            Content length in bytes or None if no content
        """
        if self.content is None:
            return None
        if isinstance(self.content, str):
            return len(self.content.encode("utf-8"))
        return len(self.content)

    @field_validator("method")
    @classmethod
    def validate_method(cls, value: str) -> str:
        """Validate and normalize the HTTP method.

        Args:
            value: The HTTP method to validate

        Returns:
            Uppercase HTTP method

        Raises:
            ValueError: If the method is invalid or empty
        """
        if not value:
            raise ValueError("HTTP method cannot be empty")

        # Convert to uppercase
        method = value.upper()

        # Check if it's a standard method
        standard_methods = {
            "GET",
            "POST",
            "PUT",
            "DELETE",
            "PATCH",
            "HEAD",
            "OPTIONS",
            "TRACE",
            "CONNECT",
        }
        if method in standard_methods:
            return method

        # Allow non-standard methods, but log a warning
        import logging

        logging.getLogger("rehttpx").warning(f"Non-standard HTTP method: {method}")
        return method

    @field_validator("url", mode="before")
    @classmethod
    def validate_url(cls, value):
        """Convert string URLs to Pydantic HttpUrl objects.

        Args:
            value: The URL value to validate

        Returns:
            Validated HttpUrl object

        Raises:
            ValidationError: If the URL is invalid
        """
        if isinstance(value, str):
            # Handle empty or invalid URLs gracefully
            if not value:
                raise ValueError("URL cannot be empty")
            return HttpUrl(value)
        return value

    @field_validator("headers")
    @classmethod
    def normalize_headers(cls, value: Dict[str, str]) -> Dict[str, str]:
        """Normalize header names and validate values.

        Args:
            value: The headers dictionary

        Returns:
            Normalized headers dictionary

        Raises:
            ValueError: If any header value is invalid
        """
        if not value:
            return {}

        normalized = {}
        for name, header_value in value.items():
            # Convert header name to lowercase for consistency
            norm_name = name.lower()

            # Validate header value
            if header_value is None:
                raise ValueError(f"Header value for '{name}' cannot be None")

            # Convert to string if it's not already
            if not isinstance(header_value, str):
                header_value = str(header_value)

            normalized[norm_name] = header_value

        return normalized
