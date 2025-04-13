"""
Bearer token authentication for HTTP requests.

This module provides a Bearer token authentication implementation for httpx and rehttpx.
Bearer authentication is a common pattern used in OAuth2, JWT, and many API
authentication schemes where a token is passed in the Authorization header.

The implementation follows RFC 6750 for bearer token usage in HTTP requests.
"""

import httpx
from pydantic import SecretStr


class BearerAuth(httpx.Auth):
    """
    Bearer Token Authentication implementation for HTTP requests.

    This authentication method adds an "Authorization" header with a Bearer token
    to each request. It is commonly used for OAuth2 and JWT authentication flows.

    The token is stored as a SecretStr to prevent accidental exposure in logs or
    debugging output.

    Examples:
        >>> from rehttpx import AsyncHTTPClient, ClientConfig, BearerAuth
        >>> from pydantic import SecretStr
        >>>
        >>> config = ClientConfig(
        ...     base_url="https://api.example.com",
        ...     auth=BearerAuth(SecretStr("your-jwt-token-here"))
        ... )
        >>> client = AsyncHTTPClient(config=config)
        >>> # All requests will now include the Authorization header

    Security:
        The token is stored securely using Pydantic's SecretStr, which masks the
        actual value in string representations and logs. However, the raw token is
        still exposed when sent in HTTP headers, so HTTPS should always be used.
    """

    def __init__(self, token: SecretStr):
        self.token = token

    def auth_flow(self, request):
        request.headers["Authorization"] = f"Bearer {self.token.get_secret_value()}"
        yield request
