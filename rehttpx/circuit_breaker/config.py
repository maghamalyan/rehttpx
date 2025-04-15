from dataclasses import dataclass, field
from typing import List, Type, Literal


@dataclass
class CircuitBreakerConfig:
    """
    Configuration for the circuit breaker pattern.

    This class configures the circuit breaker middleware, which helps prevent cascading
    failures by temporarily stopping requests to endpoints that are experiencing problems.
    The circuit breaker has three states: closed (normal operation), open (requests blocked),
    and half-open (testing if the service has recovered).

    Attributes:
        enabled: Whether the circuit breaker is enabled.
            Default: True
            Examples: True, False
            Note: Master switch for circuit breaker. Set to False to disable circuit breaking.

        failure_threshold: Number of failures before the circuit opens.
            Default: 5
            Minimum value: 1
            Recommended range: 3-10
            Examples: 5, 10, 3
            Note: How many failures must occur before the circuit opens. Lower values make
            the breaker more sensitive.

        recovery_timeout: Time in seconds to wait before trying the service again.
            Default: 30.0
            Minimum value: 1.0
            Recommended range: 15.0-300.0
            Examples: 30.0, 60.0, 300.0
            Note: How long to wait in 'open' state before attempting recovery. Should be
            long enough for transient issues to resolve.

        half_open_attempts: Number of requests to allow during half-open state.
            Default: 3
            Minimum value: 1
            Recommended range: 1-5
            Examples: 3, 1, 5
            Note: How many test requests to allow when testing if service has recovered.
            Lower values reduce impact if still failing.

        failure_statuses: HTTP status codes to consider as failures.
            Default: [500, 502, 503, 504]
            Recommended values: [500, 502, 503, 504]
            Examples: [500, 502, 503, 504], [500, 503]
            Note: HTTP status codes that indicate server failures. Typically 5xx codes.
            4xx codes usually indicate client errors, not server issues.

        failure_exceptions: Exception types to consider as failures.
            Default: []
            Note: Exception types that indicate server failures. Typically connection or
            timeout errors.

        scope: Whether to apply the breaker per client instance or per host.
            Default: "host"
            Valid values: "client", "host"
            Examples: "host", "client"
            Note: 'client' uses a single circuit breaker for all destinations. 'host' uses
            separate circuit breakers per host.

        excluded_paths: URL paths that should not trigger the circuit breaker.
            Default: []
            Examples: ["/health", "/status", "/metrics"]
            Note: Paths that should not count as failures or be blocked when circuit is open.
            Often includes monitoring endpoints.

    Examples:
        Basic circuit breaker configuration:
        ```python
        cb_config = CircuitBreakerConfig()  # Default settings
        ```

        Strict circuit breaker for critical services:
        ```python
        from rehttpx.errors import HttpConnectionError, RequestTimeoutError

        cb_config = CircuitBreakerConfig(
            enabled=True,
            failure_threshold=3,           # Open after just 3 failures
            recovery_timeout=60.0,         # Wait 1 minute before trying again
            half_open_attempts=1,          # Only allow 1 test request in half-open
            failure_statuses=[500, 503],   # Only consider these as failures
            failure_exceptions=[           # Network errors are failures
                HttpConnectionError,
                RequestTimeoutError
            ]
        )
        ```

        Host-scoped circuit breaker with exclusions:
        ```python
        cb_config = CircuitBreakerConfig(
            scope="host",                  # Separate circuit breaker per host
            excluded_paths=[
                "/health",                 # Don't count health checks as failures
                "/status"
            ]
        )
        ```

        Disable circuit breaker:
        ```python
        cb_config = CircuitBreakerConfig(enabled=False)
        ```
    """

    enabled: bool = field(default=True)
    failure_threshold: int = field(default=5)
    recovery_timeout: float = field(default=30.0)
    half_open_attempts: int = field(default=3)
    failure_statuses: List[int] = field(default_factory=lambda: [500, 502, 503, 504])
    failure_exceptions: List[Type[Exception]] = field(default_factory=list)
    scope: Literal["client", "host"] = field(default="host")
    excluded_paths: List[str] = field(default_factory=list)

    def __post_init__(self):
        """Validate configuration values after initialization."""
        # Validate failure_threshold
        if self.failure_threshold < 1:
            raise ValueError(
                f"failure_threshold must be at least 1, got {self.failure_threshold}"
            )

        # Validate recovery_timeout
        if self.recovery_timeout <= 0:
            raise ValueError(
                f"recovery_timeout must be positive, got {self.recovery_timeout}"
            )

        # Validate half_open_attempts
        if self.half_open_attempts < 1:
            raise ValueError(
                f"half_open_attempts must be at least 1, got {self.half_open_attempts}"
            )

        # Validate scope
        if self.scope not in ["client", "host"]:
            raise ValueError(f"scope must be 'client' or 'host', got {self.scope}")

        # Validate failure_statuses
        if self.failure_statuses:
            for status in self.failure_statuses:
                if status < 100 or status > 599:
                    raise ValueError(
                        f"Invalid HTTP status code: {status}. Must be between 100-599."
                    )
