"""
Authentication providers for the rehttpx library.

This module contains authentication implementations that integrate with httpx
and the rehttpx client. These authentication providers implement the
httpx.Auth protocol and can be used to authenticate requests to APIs.

Available auth providers:
- APIKeyHeaderAuth: Authenticate using an API key in a request header
- BearerAuth: Authenticate using a Bearer token in the Authorization header

Each auth provider securely handles credentials using Pydantic's SecretStr.
"""

from .header import APIKeyHeaderAuth
from .bearer import BearerAuth

__all__ = ["APIKeyHeaderAuth", "BearerAuth"]
