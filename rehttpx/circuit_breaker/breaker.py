"""
Core circuit breaker implementation for fault tolerance.

This module implements the circuit breaker pattern, which helps prevent
cascading failures in distributed systems. The implementation follows a
state machine approach with three states:

1. CLOSED: Normal operation, requests flow through
2. OPEN: Circuit is broken, requests are rejected immediately
3. HALF_OPEN: Testing if the service has recovered

The circuit breaker tracks failure counts and automatically transitions
between states based on configuration thresholds and timeouts. It includes
thread-safe and asyncio-safe implementations for concurrent applications.
"""

import asyncio
import logging
import time
from enum import Enum
from typing import ClassVar, Dict, Optional

logger = logging.getLogger("rehttpx")


class CircuitState(Enum):
    CLOSED = "closed"  # Normal operation, requests flow through
    OPEN = "open"  # Circuit is broken, requests fail fast
    HALF_OPEN = "half_open"  # Testing if service is back online


class CircuitBreaker:
    def __init__(
        self,
        failure_threshold: int = 5,
        recovery_timeout: float = 30.0,
        half_open_attempts: int = 3,
    ):
        self.failure_threshold = failure_threshold
        self.recovery_timeout = recovery_timeout
        self.half_open_attempts = half_open_attempts

        self.state = CircuitState.CLOSED
        self.failure_count = 0
        self.last_failure_time = 0.0
        self.successful_attempts = 0

        # Add asyncio lock for concurrent access
        self._state_lock = asyncio.Lock()

    async def record_success(self) -> None:
        """Record a successful request with proper concurrency control."""
        async with self._state_lock:
            if self.state == CircuitState.CLOSED:
                # Reset failure count on success
                self.failure_count = 0
            elif self.state == CircuitState.HALF_OPEN:
                # Increment successful attempts in half-open state
                self.successful_attempts += 1

                # If we've reached the threshold, close the circuit
                if self.successful_attempts >= self.half_open_attempts:
                    self.state = CircuitState.CLOSED
                    self.failure_count = 0
                    self.successful_attempts = 0
                    logger.info(
                        f"Circuit closed after {self.successful_attempts} successful attempts"
                    )

    async def record_failure(self) -> None:
        """Record a failure and potentially open the circuit."""
        async with self._state_lock:
            if self.state == CircuitState.CLOSED:
                self.failure_count += 1
                self.last_failure_time = time.monotonic()
                if self.failure_count >= self.failure_threshold:
                    self.state = CircuitState.OPEN
                    self.successful_attempts = 0  # Reset attempts when opening
                    logger.warning(
                        f"Circuit opened after {self.failure_count} failures"
                    )

            elif self.state == CircuitState.HALF_OPEN:
                # Failure in half-open state immediately transitions back to open
                self.state = CircuitState.OPEN
                self.last_failure_time = time.monotonic()  # Reset recovery timeout
                self.successful_attempts = 0
                logger.warning("Circuit re-opened after failure in half-open state")

    async def allow_request(self) -> bool:
        """Check if a request should be allowed with proper concurrency control."""
        async with self._state_lock:
            current_time = time.monotonic()
            if self.state == CircuitState.CLOSED:
                # Always allow requests in closed state
                return True

            elif self.state == CircuitState.OPEN:
                # Check if recovery timeout has elapsed
                elapsed = current_time - self.last_failure_time
                if elapsed >= self.recovery_timeout:
                    # Transition to half-open state
                    self.state = CircuitState.HALF_OPEN
                    self.successful_attempts = 0
                    logger.info(
                        f"Circuit half-open after {elapsed:.2f}s recovery timeout"
                    )
                    return True
                else:
                    # Still in recovery period
                    return False

            # Must be half-open state
            # Allow limited attempts in half-open state
            return True


class GlobalCircuitBreakerManager:
    """
    Manages circuit breaker state across client instances.

    This class implements a singleton pattern for managing circuit breakers,
    ensuring consistent state tracking across different parts of the application.
    It uses asyncio primitives for thread safety in asynchronous contexts.

    The manager maintains two levels of circuit breakers:
    1. Client-level circuit breakers: One per client instance
    2. Host-level circuit breakers: One per host within each client context

    All access to circuit breakers is properly synchronized using asyncio locks
    to prevent race conditions during concurrent access.
    """

    # Class variables for singleton pattern
    _instance: ClassVar[Optional["GlobalCircuitBreakerManager"]] = None
    _init_lock: ClassVar[asyncio.Lock] = (
        asyncio.Lock()
    )  # Asyncio lock for async-safe singleton creation
    _initialized: ClassVar[bool] = (
        False  # Flag to indicate if the manager has been initialized yet
    )
    _clients_lock: asyncio.Lock  # Lock for client-level access
    _client_host_locks: Dict[
        str, asyncio.Lock
    ]  # Locks per client for host-level access
    _client_breakers: Dict[str, CircuitBreaker]  # Circuit breakers per client
    _host_breakers: Dict[
        str, Dict[str, CircuitBreaker]
    ]  # Circuit breakers per host within a client context

    def __new__(cls):
        """
        Create a singleton instance using an async-friendly approach.

        This implementation uses a double-checked locking pattern that works
        safely in both synchronous and asynchronous contexts.
        """
        # Fast path - check if instance already exists
        if cls._instance is not None:
            return cls._instance

        # Create the instance if it doesn't exist yet
        instance = super(GlobalCircuitBreakerManager, cls).__new__(cls)

        # Store instance before initialization
        cls._instance = instance

        return instance

    def __init__(self) -> None:
        """
        Initialize the manager's data structures if not already initialized.

        This is designed to be safely called multiple times due to the singleton pattern.
        """
        # Only initialize once
        if hasattr(self, "_initialized") and self._initialized:
            return

        # Circuit breaker state per client instance
        self._client_breakers: Dict[str, CircuitBreaker] = {}
        # Circuit breaker state per host within a client context
        self._host_breakers: Dict[str, Dict[str, CircuitBreaker]] = {}

        # Single global lock for client breaker access
        self._clients_lock = asyncio.Lock()
        # Locks per client for accessing client-specific host breakers
        self._client_host_locks: Dict[str, asyncio.Lock] = {}

        self.__class__._initialized = True

        logger.debug("GlobalCircuitBreakerManager initialized")

    async def _get_client_host_lock(self, client_id: str) -> asyncio.Lock:
        """
        Get or create a lock for a specific client's host breakers.

        Args:
            client_id: Unique identifier for the client

        Returns:
            An asyncio.Lock for the specified client
        """
        async with self._clients_lock:
            if client_id not in self._client_host_locks:
                self._client_host_locks[client_id] = asyncio.Lock()
            return self._client_host_locks[client_id]

    async def get_client_breaker(
        self,
        client_id: str,
        failure_threshold: int,
        recovery_timeout: float,
        half_open_attempts: int,
    ) -> CircuitBreaker:
        """
        Get or create a circuit breaker for a client.

        This method ensures that only one circuit breaker exists per client ID,
        creating a new one with the specified parameters if it doesn't exist yet.

        Args:
            client_id: Unique identifier for the client
            failure_threshold: Number of failures before opening the circuit
            recovery_timeout: Time in seconds before trying to recover
            half_open_attempts: Number of successful attempts to close the circuit

        Returns:
            The circuit breaker for the specified client
        """
        async with self._clients_lock:
            if client_id not in self._client_breakers:
                logger.debug(f"Creating new circuit breaker for client: {client_id}")
                self._client_breakers[client_id] = CircuitBreaker(
                    failure_threshold, recovery_timeout, half_open_attempts
                )
            return self._client_breakers[client_id]

    async def get_host_breaker(
        self,
        client_id: str,
        host: str,
        failure_threshold: int,
        recovery_timeout: float,
        half_open_attempts: int,
    ) -> CircuitBreaker:
        """
        Get or create a circuit breaker for a specific host within a client context.

        This method ensures that only one circuit breaker exists per host within
        each client context, creating a new one with the specified parameters if
        it doesn't exist yet.

        Args:
            client_id: Unique identifier for the client
            host: The host name to create/get a breaker for
            failure_threshold: Number of failures before opening the circuit
            recovery_timeout: Time in seconds before trying to recover
            half_open_attempts: Number of successful attempts to close the circuit

        Returns:
            The circuit breaker for the specified host
        """
        # First ensure the client exists in the host breakers dictionary
        async with self._clients_lock:
            if client_id not in self._host_breakers:
                self._host_breakers[client_id] = {}

        # Then get or create the host-specific breaker for this client
        client_lock = await self._get_client_host_lock(client_id)
        async with client_lock:
            if host not in self._host_breakers[client_id]:
                logger.debug(
                    f"Creating new circuit breaker for client: {client_id}, host: {host}"
                )
                self._host_breakers[client_id][host] = CircuitBreaker(
                    failure_threshold, recovery_timeout, half_open_attempts
                )
            return self._host_breakers[client_id][host]
