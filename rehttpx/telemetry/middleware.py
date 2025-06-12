"""Helper async context managers to simplify metric recording from middleware."""

from __future__ import annotations

import time
from contextlib import asynccontextmanager
from typing import AsyncIterator, Mapping

from .metrics import request_duration_hist


@asynccontextmanager
async def record_latency(attrs: Mapping[str, str] | None = None) -> AsyncIterator[None]:
    """Record latency of an async block in milliseconds."""
    start = time.perf_counter()
    try:
        yield
    finally:
        elapsed_ms = (time.perf_counter() - start) * 1000
        request_duration_hist.record(elapsed_ms, attributes=attrs or {})
