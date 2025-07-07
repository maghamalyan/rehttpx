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

    The API key is stored as a :class:`rehttpx.util.secret.Secret` instance to
    prevent accidental exposure in logs or debugging output.

    Examples:
        >>> from rehttpx import ReClient, APIKeyHeaderAuth
        >>> from rehttpx.util.secret import Secret
        >>>
        >>> # Example with X-API-Key header
        >>> client = ReClient(
        ...     base_url="https://api.example.com",
        ...     auth=APIKeyHeaderAuth(
        ...         api_key=Secret("your-api-key-here"),
        ...         header_name="X-API-Key"
        ...     )
        ... )
        >>> # All requests will now include the X-API-Key header

        >>> # Example with custom vendor header
        >>> client = ReClient(
        ...     base_url="https://api.vendor.com",
        ...     auth=APIKeyHeaderAuth(
        ...         api_key=Secret("your-api-key-here"),
        ...         header_name="X-Vendor-API-Key"
        ...     )
        ... )

    Security:
        The API key is stored securely using :class:`rehttpx.util.secret.Secret`,
        which masks the actual value in string representations and logs.
        However, the raw API key is still exposed when sent in HTTP headers, so
        HTTPS should always be used.
    """

    def __init__(self, api_key: Secret[str], header_name: str):
        """Create a new :class:`APIKeyHeaderAuth` instance.

        Parameters
        ----------
        api_key : Secret[str]
            The API key wrapped in :class:`rehttpx.util.secret.Secret`.
        header_name : str
            The HTTP header that should carry the API key. A common default is
            ``"X-API-Key"`` but any custom value supported by the target API is
            allowed.
        """
        self.api_key = api_key
        self.header_name = header_name

    def auth_flow(self, request: "httpx.Request"):
        """Lazy generator that injects the API-key header.

        Conforms to the :pyclass:`httpx.Auth` contract by yielding the mutated
        request.

        Parameters
        ----------
        request : httpx.Request
            The outgoing request to decorate.

        Yields
        ------
        httpx.Request
            The same request instance after adding the API-key header.
        """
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
