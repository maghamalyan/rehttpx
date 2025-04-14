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

# Core client
from .client import Client

# Models
from .models import RequestMetrics
from .client.result import Result
from .client.response import Response
from .client.reuest import Request
from .middleware.context import RequestContext

# Configuration
from .config import (
    ClientConfig,
    TimeoutConfig,
    RetryConfig,
    CacheConfig,
    RateLimitConfig,
    CircuitBreakerConfig,
    MetricsConfig,
    MemoryCacheOptions,
    RedisCacheOptions,
)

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
    CircuitBreakerError,
    CacheError,
    RetryLimitExceeded,
    ErrorHandler,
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
    Middleware,
    DEFAULT_MIDDLEWARE_CHAIN,
    CacheMiddleware,
    MetricsMiddleware,
    CircuitBreakerMiddleware,
    RateLimitMiddleware,
    RetryMiddleware,
)

# Circuit breaker
from .circuit_breaker import CircuitBreaker, CircuitState, GlobalCircuitBreakerManager

# Rate limiting
from .rate_limit.bucket import TokenBucket
from .rate_limit.manager import GlobalRateLimitManager

# Metrics
from .metrics import MetricsCollector, MetricsExporter, DictionaryExporter
from .metrics.collector import MetricKeys

# Cache
from .cache import CacheBackend, MemoryCacheBackend, RedisCacheBackend

__version__ = "0.1.0"

__all__ = [
    # Core
    "Client",
    "__version__",
    # Models
    "RequestMetrics",
    # Config
    "ClientConfig",
    "TimeoutConfig",
    "RetryConfig",
    "CacheConfig",
    "RateLimitConfig",
    "CircuitBreakerConfig",
    "MetricsConfig",
    "MemoryCacheOptions",
    "RedisCacheOptions",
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
    "CircuitBreakerError",
    "CacheError",
    "RetryLimitExceeded",
    "ErrorHandler",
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
    "DEFAULT_MIDDLEWARE_CHAIN",
    "CacheMiddleware",
    "MetricsMiddleware",
    "CircuitBreakerMiddleware",
    "RateLimitMiddleware",
    "RetryMiddleware",
    # Metrics
    "MetricsCollector",
    "MetricsExporter",
    "DictionaryExporter",
    "MetricKeys",
    # Cache
    "CacheBackend",
    "MemoryCacheBackend",
    "RedisCacheBackend",
    # Circuit breaker
    "CircuitBreaker",
    "CircuitState",
    "GlobalCircuitBreakerManager",
    # Rate limiting
    "TokenBucket",
    "GlobalRateLimitManager",
]
