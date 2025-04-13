import logging
import time
from typing import Any, Dict

from .collector import MetricsCollector
from .exporter import MetricsExporter

logger = logging.getLogger("rehttpx")


class DictionaryExporter(MetricsExporter):
    """
    Simple metrics exporter that formats metrics as a structured dictionary.

    This exporter retrieves metrics from a MetricsCollector and organizes them
    into a structured dictionary format that's suitable for JSON serialization,
    logging, or further processing. It performs minimal transformations like
    rounding floating point values and organizing metrics by category.

    Use cases:
    - Testing and debugging
    - Logging metrics in a structured format
    - Providing metrics to JSON APIs
    - Serializing metrics for storage
    - Input for dashboard libraries

    Example:
        >>> collector = MetricsCollector()
        >>> exporter = DictionaryExporter(collector)
        >>> # Record some metrics...
        >>> metrics_dict = await exporter.export()
        >>> print(json.dumps(metrics_dict, indent=2))  # Pretty print as JSON
    """

    def __init__(self, collector: MetricsCollector):
        """
        Initialize the dictionary exporter with a metrics collector.

        Args:
            collector: The metrics collector to export data from
        """
        self.collector = collector

    async def export(
        self, include_trends: bool = False, include_recent: bool = False
    ) -> Dict[str, Any]:
        """
        Export metrics as a structured dictionary.

        This method retrieves the metrics summary from the collector,
        applies some basic formatting (rounding, organization), and
        returns a nested dictionary with all the collected metrics.

        The structure follows a namespaced approach with 'rehttpx' as
        the top-level key, and metrics organized by category below that.

        Args:
            include_trends: Whether to include trend analysis (multiple time windows)
            include_recent: Whether to include recent metrics (last 5 minutes)

        Returns:
            Dictionary containing formatted metrics ready for serialization,
            logging, or further processing
        """
        # Get raw metrics from collector
        summary = await self.collector.get_summary()

        # Format basic metrics for export
        formatted_metrics = {
            "rehttpx": {
                "metadata": {
                    "timestamp": time.time(),
                    "time_span_seconds": summary.get("time_span_seconds", 0),
                    "rates": {
                        "requests_per_second": summary.get("requests_per_second", 0),
                        "errors_per_second": summary.get("errors_per_second", 0),
                    },
                },
                "requests": {
                    "total": summary["total_requests"],
                    "successful": summary["successful_requests"],
                    "success_rate": round(summary["success_rate"] * 100, 2),
                },
                "status_codes": summary["status_codes"],
                "errors": summary["errors"],
                "durations": {
                    "min_ms": summary["durations"].get("min_ms", 0),
                    "max_ms": summary["durations"].get("max_ms", 0),
                    "avg_ms": round(summary["durations"].get("avg_ms", 0), 2),
                },
                "middleware": summary["middleware"],
            }
        }

        # Include recent metrics if requested (last 5 minutes)
        if include_recent:
            recent = await self.collector.get_recent_metrics(300)  # 5 minutes

            # Format recent metrics and add to the output
            formatted_metrics["rehttpx"]["recent"] = {
                "window_seconds": recent["window_seconds"],
                "requests": {
                    "total": recent["total_requests"],
                    "successful": recent["successful_requests"],
                    "success_rate": round(recent["success_rate"] * 100, 2),
                    "requests_per_second": recent["requests_per_second"],
                },
                "errors_per_second": recent["errors_per_second"],
                "status_codes": recent["status_codes"],
                "errors": recent["errors"],
                "durations": {
                    "min_ms": recent["durations"].get("min_ms", 0)
                    if recent["durations"]
                    else 0,
                    "max_ms": recent["durations"].get("max_ms", 0)
                    if recent["durations"]
                    else 0,
                    "avg_ms": round(recent["durations"].get("avg_ms", 0), 2)
                    if recent["durations"]
                    else 0,
                    "p95_ms": round(recent["durations"].get("p95_ms", 0), 2)
                    if recent["durations"]
                    else 0,
                },
            }

        # Include trend analysis if requested
        if include_trends:
            # Get trends for 1 minute, 5 minutes, 15 minutes, 1 hour
            trends = await self.collector.get_trends([60, 300, 900, 3600])

            # Format trend data for export
            formatted_metrics["rehttpx"]["trends"] = {
                "windows": trends["windows"],
                "trends": trends.get("trends", {}),
            }

        logger.debug(f"Exported metrics: {formatted_metrics}")
        return formatted_metrics

    async def export_trends(self) -> Dict[str, Any]:
        """
        Export trend analysis of metrics across multiple time windows.

        This is a convenience method that calls export() with include_trends=True.

        Returns:
            Dictionary containing trend analysis ready for visualization
        """
        return await self.export(include_trends=True)

    async def export_recent(self) -> Dict[str, Any]:
        """
        Export recent metrics (last 5 minutes).

        This is a convenience method that calls export() with include_recent=True.

        Returns:
            Dictionary containing recent metrics
        """
        return await self.export(include_recent=True)
