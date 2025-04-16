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
from .client.request import Request

# Configuration
from .config import (
    ClientConfig,
    TimeoutConfig,
    MetricsConfig,
)
from .cache.config import CacheConfig
from .cache.backend.config import (
    RedisCacheBackendConfig,
    MemoryCacheBackendConfig,
    RedisConnectionConfig,
)
from .circuit_breaker.config import CircuitBreakerConfig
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
    RequestContext,
    CallableMiddleware,
    LifecycleMiddleware,
    Middleware,
    MiddlewareChain,
)

# Circuit breaker
from .circuit_breaker import (
    CircuitBreaker,
    CircuitState,
    GlobalCircuitBreakerManager,
    CircuitBreakerMiddleware,
)

# Rate limiting
from .rate_limit import TokenBucket, GlobalRateLimitManager, RateLimitMiddleware

# Metrics
from .metrics import (
    MetricsCollector,
    MetricsExporter,
    DictionaryExporter,
    MetricKeys,
)
from .metrics.middleware import MetricsMiddleware

# Cache
from .cache import CacheBackend, CacheMiddleware

__version__ = "0.1.0"

__all__ = [
    # Core
    "Client",
    "Result",
    "Response",
    "Request",
    "__version__",
    # Models
    "RequestMetrics",
    # Config
    "ClientConfig",
    "TimeoutConfig",
    "RetryConfig",
    "RateLimitConfig",
    "CircuitBreakerConfig",
    "MetricsConfig",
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
    "MiddlewareChain",
    "CallableMiddleware",
    "LifecycleMiddleware",
    "RequestContext",
    # Metrics
    "MetricsCollector",
    "MetricsExporter",
    "DictionaryExporter",
    "MetricKeys",
    "MetricsMiddleware",
    # Cache
    "CacheBackend",
    "CacheMiddleware",
    # Circuit breaker
    "CircuitBreaker",
    "CircuitState",
    "GlobalCircuitBreakerManager",
    "CircuitBreakerMiddleware",
    # Rate limiting
    "TokenBucket",
    "GlobalRateLimitManager",
    "RateLimitMiddleware",
]
