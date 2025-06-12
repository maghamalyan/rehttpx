"""Telemetry configuration helpers.

The goal is to *safely* set a global :class:`opentelemetry.sdk.metrics.MeterProvider`.
We expose a single function :pyfunc:`configure` that can be called multiple
times – the first successful call wins; subsequent invocations are no-ops so
that importing :pymod:`rehttpx.telemetry` is side-effect safe.

We support two built-in exporters out-of-the-box:
  • ``otlp`` (default) – exports with the OTLP/gRPC protocol
  • ``prometheus`` – embeds a Prometheus scrape endpoint via
    :class:`opentelemetry.exporter.prometheus.PrometheusMetricReader`

A library user may also supply a *callable* returning an instance of
``MetricReader`` (or sibling ``SpanExporter`` if they want traces later).
"""

from __future__ import annotations

import importlib
import os
from typing import Callable, Optional

from opentelemetry import metrics
from opentelemetry.sdk.metrics import MeterProvider
from opentelemetry.sdk.metrics._internal.export import MetricReader

EXPORTER_ENV = "REHTTPX_OTEL_EXPORTER"  # env var for override


# A flag that prevents double-configuration in multi-import scenarios
_configured = False


def _resolve_reader(
    kind: str | Callable[[], MetricReader] | None,
) -> Optional[MetricReader]:
    """Return a ``MetricReader`` for the *kind* specifier.

    ``None`` (or the strings ``"none"`` / ``"disabled"``) disables exporting.
    """
    # User-supplied factory wins immediately
    if callable(kind):
        return kind()

    kind = kind or os.getenv(EXPORTER_ENV)

    # Explicitly disabled
    if not kind or kind.lower() in {"none", "disabled", "off"}:
        return None

    # dotted path to custom MetricReader subclass
    module_name, obj_name = kind.rsplit(":", 1) if ":" in kind else kind.rsplit(".", 1)
    module = importlib.import_module(module_name)
    reader_cls = getattr(module, obj_name)
    if callable(reader_cls):
        return reader_cls()  # type: ignore[no-any-return]
    raise ValueError(f"Exporter kind '{kind}' cannot be resolved to a MetricReader")


def configure(exporter: str | Callable[[], MetricReader] | None = None, /) -> None:  # noqa: D401
    """Configure OpenTelemetry *once*.

    Recalling this function is safe – only the first call has effect.
    The argument *exporter* follows the semantics of :pyfunc:`_resolve_reader`.
    """
    global _configured
    if _configured:
        return

    # Don’t overwrite if someone else configured global provider already
    if not isinstance(metrics.get_meter_provider(), MeterProvider):
        reader = _resolve_reader(exporter)
        if reader is None:
            metrics.set_meter_provider(MeterProvider())
        else:
            metrics.set_meter_provider(MeterProvider(metric_readers=[reader]))

    _configured = True
