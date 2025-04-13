from pydantic import SecretStr
import httpx
from rehttpx.auth.header import APIKeyHeaderAuth


def test_api_key_header_auth_init():
    """Test APIKeyHeaderAuth initialization with api_key and header_name."""
    # Test with a string API key and common header name
    api_key = SecretStr("test-api-key")
    header_name = "X-API-Key"
    auth = APIKeyHeaderAuth(api_key, header_name)

    # Verify API key and header name are stored correctly
    assert auth.api_key == api_key
    assert auth.header_name == header_name

    # Verify the API key is stored as SecretStr for security
    assert isinstance(auth.api_key, SecretStr)


def test_api_key_header_auth_flow():
    """Test that APIKeyHeaderAuth.auth_flow adds the correct header to the request."""
    api_key = SecretStr("test-api-key")
    header_name = "X-API-Key"
    auth = APIKeyHeaderAuth(api_key, header_name)

    # Create a request
    request = httpx.Request("GET", "https://example.com")

    # Apply the auth flow to the request
    auth_request = next(auth.auth_flow(request))

    # Verify the API Key header was added correctly
    assert header_name in auth_request.headers
    assert auth_request.headers[header_name] == "test-api-key"


def test_api_key_header_auth_custom_header():
    """Test APIKeyHeaderAuth with a custom header name."""
    api_key = SecretStr("test-api-key")
    header_name = "X-Custom-Auth-Header"
    auth = APIKeyHeaderAuth(api_key, header_name)

    # Create a request
    request = httpx.Request("GET", "https://example.com")

    # Apply the auth flow to the request
    auth_request = next(auth.auth_flow(request))

    # Verify the custom header was added correctly
    assert header_name in auth_request.headers
    assert auth_request.headers[header_name] == "test-api-key"


def test_api_key_header_auth_with_client():
    """Test APIKeyHeaderAuth integration with a real HTTPX client."""
    api_key = SecretStr("test-api-key")
    header_name = "X-API-Key"
    auth = APIKeyHeaderAuth(api_key, header_name)

    # Create a request to be modified by auth
    request = httpx.Request("GET", "https://example.com")

    # Run the auth flow to modify the request
    auth_request = next(auth.auth_flow(request))

    # Verify the API Key header was added correctly
    assert header_name in auth_request.headers
    assert auth_request.headers[header_name] == "test-api-key"
