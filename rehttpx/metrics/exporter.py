from abc import ABC, abstractmethod
from typing import Any


class MetricsExporter(ABC):
    """
    Abstract base class for metrics exporters.

    This interface defines the contract for classes that export metrics collected
    by a MetricsCollector to external systems or formats. Implementations of this
    class should handle formatting, serialization, and transmission of metrics
    to their target destinations.

    Common export targets include:
    - Logging systems
    - Monitoring services (Prometheus, Datadog, New Relic, etc.)
    - Files (JSON, CSV)
    - Dashboards
    - In-memory data structures

    Implementations should maintain a reference to a MetricsCollector instance
    and retrieve data from it when exporting.
    """

    @abstractmethod
    async def export(
        self, include_trends: bool = False, include_recent: bool = False
    ) -> Any:
        """
        Export metrics to the target system.

        This method should be implemented to:
        1. Retrieve metrics from a MetricsCollector
        2. Format them appropriately for the target system
        3. Send/store the formatted metrics

        Returns:
            Implementation-specific result of the export operation.
            The return type depends on the specific exporter implementation.
        """
        pass
