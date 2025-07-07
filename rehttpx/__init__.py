"""
rehttpx: An enhanced async HTTP client library built on top of httpx.

This library provides a robust HTTP client with built-in middleware support for:
- Caching responses
- Rate limiting requests
- Circuit breaking for fault tolerance
- Comprehensive metrics collection
- Automatic retries with backoff
- Configurable error handling

It aims to simplify building resilient HTTP clients for high-volume API integrations.
"""

# Models
from .response import Response
from .request import Request

# Configuration
from .cache.config import CacheConfig
from .cache.backend.config import (
    RedisCacheBackendConfig,
    MemoryCacheBackendConfig,
    RedisConnectionConfig,
)
from .rate_limit.config import RateLimitConfig
from .retry.config import RetryConfig

# Auth
from .auth import APIKeyHeaderAuth, BearerAuth

# Errors
from .errors import (
    HTTPError,
    ValidationError,
    NetworkError,
    ClientError,
    ServerError,
    RequestTimeoutError,
    RateLimitError,
    CacheError,
    RetryLimitExceeded,
    # More specific client errors
    BadRequestError,
    UnauthorizedError,
    ForbiddenError,
    NotFoundError,
    MethodNotAllowedError,
    ConflictError,
    GoneError,
    UnprocessableEntityError,
    # More specific server errors
    InternalServerError,
    BadGatewayError,
    ServiceUnavailableError,
    GatewayTimeoutError,
    # Redirection errors
    RedirectionError,
    # Network-specific errors
    ConnectTimeoutError,
    ReadTimeoutError,
    WriteTimeoutError,
    HttpConnectionError,
    # Specific token bucket error
    TokenBucketError,
)

# Middleware
from .middleware import (
    RequestContext,
    CallableMiddleware,
    LifecycleMiddleware,
    Middleware,
    MiddlewareChain,
)

# Rate limiting
from .rate_limit import RateLimiter, TokenBucketLimiter, RateLimitMiddleware

# Cache
from .cache import CacheBackend, CacheMiddleware

# Core client
from .client import ReClient

# API functions
from .client import (
    delete,
    get,
    head,
    options,
    patch,
    post,
    put,
    request,
)


__version__ = "0.1.0"

__all__ = [
    # Core
    "ReClient",
    "Response",
    "Request",
    "__version__",
    # API functions
    "delete",
    "get",
    "head",
    "options",
    "patch",
    "post",
    "put",
    "request",
    # Config
    "RetryConfig",
    "RateLimitConfig",
    "CacheConfig",
    "RedisCacheBackendConfig",
    "MemoryCacheBackendConfig",
    "RedisConnectionConfig",
    # Auth
    "APIKeyHeaderAuth",
    "BearerAuth",
    # Errors - Base types
    "HTTPError",
    "ValidationError",
    "NetworkError",
    "ClientError",
    "ServerError",
    "RequestTimeoutError",
    "RateLimitError",
    "CacheError",
    "RetryLimitExceeded",
    "RedirectionError",
    # Errors - Specific client errors
    "BadRequestError",
    "UnauthorizedError",
    "ForbiddenError",
    "NotFoundError",
    "MethodNotAllowedError",
    "ConflictError",
    "GoneError",
    "UnprocessableEntityError",
    # Errors - Specific server errors
    "InternalServerError",
    "BadGatewayError",
    "ServiceUnavailableError",
    "GatewayTimeoutError",
    # Errors - Network specific
    "ConnectTimeoutError",
    "ReadTimeoutError",
    "WriteTimeoutError",
    "HttpConnectionError",
    "TokenBucketError",
    # Middleware
    "Middleware",
    "MiddlewareChain",
    "CallableMiddleware",
    "LifecycleMiddleware",
    "RequestContext",
    # Cache
    "CacheBackend",
    "CacheMiddleware",
    # Rate limiting
    "RateLimiter",
    "TokenBucketLimiter",
    "RateLimitMiddleware",
]
