import datetime
from typing import Dict, Optional, List, Any

from httpx import codes
from pydantic import BaseModel, Field, field_validator

from .request import Request


class Response(BaseModel):
    """Internal representation of a received HTTP response.

    This class encapsulates all information about an HTTP response, including status code,
    headers, content body, and timing information. It also provides convenient properties
    for common operations like checking status categories, accessing response text, and
    parsing JSON.

    Attributes:
        status_code: HTTP status code (e.g., 200, 404, 500)
        headers: HTTP response headers as key-value pairs
        content: Raw response body as bytes
        encoding: Character encoding of the response (detected or specified)
        http_version: HTTP protocol version (e.g., "1.1")
        elapsed: Time taken for the request to complete
        request: The original Request object that led to this Response
        history: List of redirect Response objects if redirects were followed

    Examples:
        Creating a simple success response:
        ```python
        response = Response(
            status_code=200,
            content=b'{"success": true}',
            headers={"Content-Type": "application/json"},
            request=request  # Original request object
        )
        ```

        Checking response status:
        ```python
        if response.is_success:
            data = response.json()
        elif response.is_client_error:
            handle_client_error(response)
        elif response.is_server_error:
            handle_server_error(response)
        ```

        Working with redirects:
        ```python
        # Get the full redirect chain
        redirect_urls = response.redirect_chain

        # Check if redirects were followed
        if response.redirect_count > 0:
            print(f"Request was redirected {response.redirect_count} times")
            print(f"Original URL: {redirect_urls[0]}")
            print(f"Final URL: {redirect_urls[-1]}")
        ```
    """

    status_code: int = Field(..., description="HTTP status code", ge=100, lt=600)
    headers: Dict[str, str] = Field(
        default_factory=dict, description="HTTP response headers as key-value pairs"
    )
    content: bytes = Field(..., description="Raw response body as bytes")
    encoding: Optional[str] = Field(
        default=None, description="Character encoding of the response"
    )
    http_version: str = Field(default="1.1", description="HTTP protocol version")
    elapsed: datetime.timedelta = Field(
        default_factory=lambda: datetime.timedelta(0),
        description="Time taken for the request to complete",
    )
    request: Request = Field(
        ..., description="The original Request object that led to this Response"
    )
    history: List["Response"] = Field(
        default_factory=list,
        description="List of redirect Response objects if redirects were followed",
    )

    @property
    def text(self) -> str:
        """Get response body as text, using the specified or detected encoding.

        Returns:
            Decoded string representation of the response body

        Raises:
            UnicodeDecodeError: If the content cannot be decoded with the specified encoding
        """
        encoding = self.encoding or "utf-8"
        return self.content.decode(encoding)

    @property
    def is_success(self) -> bool:
        """Check if response status indicates success (2xx range).

        Returns:
            True if status code is in the 200-299 range, False otherwise
        """
        return 200 <= self.status_code < 300

    @property
    def is_redirect(self) -> bool:
        """Check if response status indicates a redirect (3xx range).

        Returns:
            True if status code is in the 300-399 range, False otherwise
        """
        return 300 <= self.status_code < 400

    @property
    def is_client_error(self) -> bool:
        """Check if response status indicates a client error (4xx range).

        Returns:
            True if status code is in the 400-499 range, False otherwise
        """
        return 400 <= self.status_code < 500

    @property
    def is_server_error(self) -> bool:
        """Check if response status indicates a server error (5xx range).

        Returns:
            True if status code is in the 500-599 range, False otherwise
        """
        return 500 <= self.status_code < 600

    @property
    def redirect_chain(self) -> List[str]:
        """Get the complete redirect chain including this response.

        Returns:
            A list of URLs in the redirect chain, starting with the first request
            and ending with the final URL.
        """
        urls = [response.request.url_str for response in self.history]
        urls.append(self.request.url_str)
        return urls

    @property
    def redirect_count(self) -> int:
        """Get the number of redirects that occurred.

        Returns:
            The number of redirects (length of history).
        """
        return len(self.history)

    @property
    def reason_phrase(self) -> str:
        """Get the standard reason phrase for the response status code.

        Returns:
            Standard HTTP reason phrase for the status code (e.g., "OK" for 200)
        """
        return codes.get_reason_phrase(self.status_code)

    def json(self, **kwargs: Any) -> Any:
        """Parse response body as JSON.

        Args:
            **kwargs: Additional arguments to pass to json.loads()

        Returns:
            Parsed JSON data (typically dict or list)

        Raises:
            json.JSONDecodeError: If the response body is not valid JSON
        """
        import json

        return json.loads(self.text, **kwargs)

    @field_validator("content")
    @classmethod
    def validate_content(cls, value: bytes) -> bytes:
        """Validate the response content.

        Args:
            value: The content to validate

        Returns:
            The validated content

        Raises:
            ValueError: If the content is None
        """
        if value is None:
            # Return empty bytes instead of raising an error
            return b""
        return value

    @field_validator("encoding")
    @classmethod
    def validate_encoding(cls, value: Optional[str]) -> Optional[str]:
        """Validate the response encoding.

        Args:
            value: The encoding to validate

        Returns:
            The validated encoding

        Raises:
            ValueError: If the encoding is invalid
        """
        if not value:
            return None

        # Check if the encoding is valid
        try:
            "test".encode(value)
            return value
        except LookupError:
            raise ValueError(f"Invalid encoding: {value}")

    @property
    def content_type(self) -> Optional[str]:
        """Get the content type from the Content-Type header.

        Returns:
            The content type or None if not specified
        """
        content_type = self.headers.get("content-type")
        if not content_type:
            return None

        # Strip charset and parameters
        if ";" in content_type:
            content_type = content_type.split(";")[0].strip()

        return content_type

    @property
    def content_length(self) -> int:
        """Get the content length in bytes.

        Returns:
            Content length in bytes
        """
        return len(self.content)
