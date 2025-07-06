from typing import Optional

from ..config import RetryConfig
from rehttpx.response import Response
from rehttpx.errors.exceptions import HTTPError
from ..header_parser import RetryAfterHeaderParser
from .interface import RetryStrategy, ShouldRetryResult


class DefaultRetryStrategy(RetryStrategy):
    def __init__(self, config: RetryConfig):
        self._config = config
        self._backoff = config.get_backoff()
        self._header_parser: Optional[RetryAfterHeaderParser] = None
        if config.respect_retry_after_header:
            self._header_parser = RetryAfterHeaderParser()

    def should_retry(
        self,
        attempt: int,
        exception: Exception | None = None,
        response: Response | None = None,
    ) -> ShouldRetryResult:
        if attempt >= self._config.max_retries:
            return ShouldRetryResult(False, True)
        if self._config.retry_methods != "all" and response:
            if response.request.method not in self._config.retry_methods:
                return ShouldRetryResult(False, False)

        if exception is not None and self._config.retry_on:
            res = self._config.retry_on(exception)
            return ShouldRetryResult(res, False)
        if isinstance(exception, HTTPError) and exception:
            res = exception.is_retryable()
            return ShouldRetryResult(res, False)
        if exception is None:
            return ShouldRetryResult(True, False)
        return ShouldRetryResult(False, False)

    def get_delay(
        self,
        attempt: int,
        exception: Exception | None = None,
        response: Response | None = None,
    ) -> float:
        if self._header_parser and response:
            delay = self._header_parser.parse(response.headers.get("Retry-After"))
            if delay is not None:
                return delay
        return self._backoff.next_delay(attempt)
