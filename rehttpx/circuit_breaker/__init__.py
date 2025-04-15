"""
Circuit breaker implementation for fault tolerance.

This module provides a circuit breaker pattern implementation that helps prevent
cascading failures when interacting with failing services. The circuit breaker
tracks failures and "trips" when a threshold is reached, preventing further
requests for a recovery period.

Key components:
- CircuitBreaker: Manages the state machine for an individual breaker
- CircuitState: Enum representing possible states (CLOSED, OPEN, HALF_OPEN)
- GlobalCircuitBreakerManager: Singleton that manages breakers across client instances

The circuit breaker can be scoped per client or per host, allowing fine-grained
control over which endpoints are protected by the breaker.
"""

from .breaker import CircuitBreaker, CircuitState, GlobalCircuitBreakerManager
from .middleware import CircuitBreakerMiddleware

__all__ = [
    "CircuitBreaker",
    "CircuitState",
    "GlobalCircuitBreakerManager",
    "CircuitBreakerMiddleware",
]
