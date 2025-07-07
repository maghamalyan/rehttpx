"""
API key authentication via HTTP headers.

This module provides an API key-based authentication implementation where
the API key is passed in a customizable HTTP header. This is a common pattern
used by many APIs that require an API key for authentication/authorization.

The implementation allows configuring the header name to accommodate different
API providers that may use different header conventions (e.g., X-API-Key,
X-Auth-Token, etc.).
"""

import httpx

from rehttpx.logging import get_logger
from rehttpx.util.secret import Secret

logger = get_logger(__name__)


class APIKeyHeaderAuth(httpx.Auth):
    """
    API Key Authentication using custom HTTP headers.

    This authentication method adds an API key to the request headers using a
    specified header name. Common examples include X-API-Key, Authorization,
    or custom vendor-specific headers.

    The API key is stored as a SecretStr to prevent accidental exposure in logs
    or debugging output.

    Examples:
        >>> from rehttpx import Client, ClientConfig, APIKeyHeaderAuth
        >>> from pydantic import SecretStr
        >>>
        >>> # Example with X-API-Key header
        >>> config = ClientConfig(
        ...     base_url="https://api.example.com",
        ...     auth=APIKeyHeaderAuth(
        ...         api_key=SecretStr("your-api-key-here"),
        ...         header_name="X-API-Key"
        ...     )
        ... )
        >>> client = Client(config=config)
        >>> # All requests will now include the X-API-Key header

        >>> # Example with custom vendor header
        >>> config = ClientConfig(
        ...     base_url="https://api.vendor.com",
        ...     auth=APIKeyHeaderAuth(
        ...         api_key=SecretStr("your-api-key-here"),
        ...         header_name="X-Vendor-API-Key"
        ...     )
        ... )

    Security:
        The API key is stored securely using Pydantic's SecretStr, which masks the
        actual value in string representations and logs. However, the raw API key is
        still exposed when sent in HTTP headers, so HTTPS should always be used.
    """

    def __init__(self, api_key: Secret[str], header_name: str):
        self.api_key = api_key
        self.header_name = header_name

    def auth_flow(self, request):
        request.headers[self.header_name] = self.api_key.get_secret_value()

        logger.debug(
            "API key header injected",
            extra={
                "event": "auth_header_set",
                "header": self.header_name,
                "key_length": len(self.api_key.get_secret_value()),
            },
        )

        yield request
