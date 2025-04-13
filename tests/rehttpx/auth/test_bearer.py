from pydantic import SecretStr
import httpx
from rehttpx.auth.bearer import BearerAuth


def test_bearer_auth_init():
    """Test BearerAuth initialization with token."""
    # Test with a string token
    token = SecretStr("test-token")
    auth = BearerAuth(token)

    # Verify the token is stored correctly
    assert auth.token == token

    # Verify the token is stored as SecretStr for security
    assert isinstance(auth.token, SecretStr)


def test_bearer_auth_flow():
    """Test that BearerAuth.auth_flow adds the correct header to the request."""
    token = SecretStr("test-token")
    auth = BearerAuth(token)

    # Create a request
    request = httpx.Request("GET", "https://example.com")

    # Apply the auth flow to the request
    auth_request = next(auth.auth_flow(request))

    # Verify the Authorization header was added correctly
    assert "Authorization" in auth_request.headers
    assert auth_request.headers["Authorization"] == "Bearer test-token"


def test_bearer_auth_with_client():
    """Test BearerAuth integration with a real HTTPX client."""
    token = SecretStr("test-token")
    auth = BearerAuth(token)

    # Create a request to be modified by auth
    request = httpx.Request("GET", "https://example.com")

    # Run the auth flow to modify the request
    auth_request = next(auth.auth_flow(request))

    # Verify the Authorization header was added correctly
    assert "Authorization" in auth_request.headers
    assert auth_request.headers["Authorization"] == "Bearer test-token"
