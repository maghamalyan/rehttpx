"""
Bearer token authentication for HTTP requests.

This module provides a Bearer token authentication implementation for httpx and rehttpx.
Bearer authentication is a common pattern used in OAuth2, JWT, and many API
authentication schemes where a token is passed in the Authorization header.

The implementation follows RFC 6750 for bearer token usage in HTTP requests and
stores the token using :class:`rehttpx.util.secret.Secret` to avoid accidental
exposure.
"""

import httpx

from rehttpx.logging import get_logger
from rehttpx.util.secret import Secret

logger = get_logger(__name__)


class BearerAuth(httpx.Auth):
    """
    Bearer Token Authentication implementation for HTTP requests.

    This authentication method adds an "Authorization" header with a Bearer token
    to each request. It is commonly used for OAuth2 and JWT authentication flows.

    The token is stored as a :class:`rehttpx.util.secret.Secret` instance to
    prevent accidental exposure in logs or debugging output.

    Examples:
        >>> from rehttpx import ReClient, BearerAuth
        >>> from rehttpx.util.secret import Secret
        >>>
        >>> client = ReClient(
        ...     base_url="https://api.example.com",
        ...     auth=BearerAuth(Secret("your-jwt-token-here"))
        ... )
        >>> # All requests made with `client` will now include the Authorization header

    Security:
        The token is stored securely using :class:`rehttpx.util.secret.Secret`,
        which masks the actual value in string representations and logs.
        However, the raw token is still exposed when sent in HTTP headers, so
        HTTPS should always be used.
    """

    def __init__(self, token: Secret[str]) -> None:
        """Create a new :class:`BearerAuth` instance.

        Parameters
        ----------
        token : Secret[str]
            A bearer token wrapped in :class:`rehttpx.util.secret.Secret`. The raw
            token value is retrieved via :py:meth:`~rehttpx.util.secret.Secret.get_secret_value` when
            preparing the outgoing HTTP request and is **never** exposed via the
            public representation of this class.
        """
        self.token = token

    def auth_flow(self, request: "httpx.Request"):
        """Lazy generator that injects the *Authorization* header.

        This method complies with the :py:class:`httpx.Auth` interface.  It is
        invoked by *httpx* once for every outgoing request.  Rehttpx never calls
        it directly.

        The header takes the following form::

            Authorization: Bearer <token>

        Parameters
        ----------
        request : httpx.Request
            The outbound request instance to be authenticated.

        Yields
        ------
        httpx.Request
            The same request instance with the *Authorization* header set.
        """
        # Apply Authorization header
        request.headers["Authorization"] = f"Bearer {self.token.get_secret_value()}"

        logger.debug(
            "Authorization header injected",
            extra={
                "event": "auth_header_set",
                "scheme": "Bearer",
                "token_length": len(self.token.get_secret_value()),
            },
        )

        yield request
